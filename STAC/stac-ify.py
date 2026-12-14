"""Create the LEON Pilot 1 STAC catalogue for ESA's Project Results Repository."""

import datetime
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import pystac
import rasterio as rio
import utils
from pystac.layout import CustomLayoutStrategy
from rio_cogeo.cogeo import cog_validate
from rio_stac.stac import create_stac_item
from shapely.geometry import mapping

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR / "data"
STAC_DIR = SCRIPT_DIR / "STAC"
DESCRIPTIONS_DIR = SCRIPT_DIR / "descriptions"
THUMBNAILS_DIR = SCRIPT_DIR / "thumbnails"
THUMBNAIL_NAME = "thumbnail.png"

# https://github.com/Assimila/LEON-P1/blob/v0.1.0/STAC-extension/leon-nature-finance-extension.schema.json
LEON_P1_EXT_SCHEMA_URI = (
    "https://raw.githubusercontent.com/Assimila/LEON-P1/v0.1.0/"
    "STAC-extension/leon-nature-finance-extension.schema.json"
)
S2_SPATIAL_RESOLUTION_M = 10

CATALOG_ID = "leon-p1"
CATALOG_TITLE = "LEON Pilot 1 - Water Quality (Brazil)"
CATALOG_DESCRIPTION = (
    "Output experimental dataset of LEON Pilot 1 for a selected area of the "
    "Jequitinhonha River watershed, Minas Gerais, Brazil. The products are a "
    "2018-2022 NDTI monthly baseline, a 2025 hotspot and persistence raster, "
    "and the 2025 Water Quality Risk Index."
)

LICENSE = "CC-BY-NC-4.0"  # specified by Gerardo

OSC_PROJECT = "LEON"
OSC_PROJECT_DESCRIPTION = (DESCRIPTIONS_DIR / "LEON.md").read_text()
OSC_PROJECT_WEBSITE = "https://www.leon-naturefinance.org/"
OSC_INITIATIVE = "apex"
OSC_CONTRACT_NUMBER = "4000146275/24/I-NS"
OSC_MISSIONS = ["sentinel-2"]

# guessed from the data package name `1. Data_shared_Feb2026.zip`
PROCESSING_DATETIME = datetime.datetime(2026, 2, 1, tzinfo=datetime.timezone.utc)

SCIENTIFIC_PUBLICATIONS: list[utils.scientific_ext.Publication] = []  # TODO


# Allowed themes in the PRR are
# `athmosphere`,`cryosphere`,`land`,`magntosphere-ionosphere`,`oceans`,`solid-earth`
THEMES: list[utils.themes_ext.ThemeObject] = [
    utils.themes_ext.ThemeObject(
        # scheme as instructed by https://github.com/stac-extensions/osc/tree/v1.0.0#themes
        scheme="https://github.com/stac-extensions/osc#theme",
        concepts=[
            utils.themes_ext.ThemeConcept(
                id="land",
            )
        ],
    )
]


def load_stac_from_data(filename: str) -> pystac.STACObject:
    """Read a STAC JSON document from the data directory.

    These were supplied by the project team,
    but are not sufficient for ESA's PRR.

    The returned object is a Collection or an Item, following the document's
    `type`. The file is parsed, not validated. The team Item documents
    carry placeholder geometries and asset links; use their properties, not
    those links.
    """
    return pystac.read_file(str(DATA_DIR / filename))


collection = load_stac_from_data("LEON_P1_WATER_QUALITY_BRAZIL.collection.json")
if not isinstance(collection, pystac.Collection):
    raise TypeError

KEYWORDS = collection.keywords
PROVIDERS = collection.providers


@dataclass(frozen=True)
class CollectionSpec:
    id: str
    data_path: str
    metadata_json: str
    osc_variables: tuple[str, ...]
    cf_parameters: tuple[utils.cf_ext.CFObject, ...]


# NDTI is a dimensionless turbidity proxy, not a measured turbidity.
NDTI_CF_PARAMETER = utils.cf_ext.CFObject(name="sea_water_turbidity", unit="1")
# Normalised 0-1 score, following the Pilot 6 pattern for a fraction-like index.
WQRI_CF_PARAMETER = utils.cf_ext.CFObject(name="area_fraction", unit="1")


COLLECTION_SPECS: tuple[CollectionSpec, ...] = (
    CollectionSpec(
        id="baseline-monthly-climatology-2018-2022",
        data_path="P1_BaselineMonthlyClimatology_2018_2022_v1.tif",
        metadata_json="P1_BaselineMonthlyClimatology_2018-2022_v1.json",
        osc_variables=("NDTI baseline",),
        cf_parameters=(NDTI_CF_PARAMETER,),
    ),
    CollectionSpec(
        id="annual-hotspot-persistence-2025",
        data_path="P1_AnnualHotspotPersistence 2025_v1.tif",
        metadata_json="P1_AnnualHotspotPersistence 2025_v1.json",
        osc_variables=("Hotspot persistence",),
        cf_parameters=(NDTI_CF_PARAMETER,),
    ),
    # TODO: uncomment once geojson is available
    # CollectionSpec(
    #     id="water-quality-risk-index-2025",
    #     data_path="P1_WaterQualityRiskIndex_2025_v1.geojson",
    #     metadata_json="P1_WaterQualityRiskIndex_2025_v1.json",
    #     osc_variables=("Water quality risk index",),
    #     cf_parameters=(WQRI_CF_PARAMETER,),
    # ),
)


def check_cog(path: Path, verbose: bool = True) -> bool:
    """
    Returns:
        True if the file is a valid COG, False otherwise.
    """
    is_valid, errors, warnings = cog_validate(path, quiet=True)
    if verbose:
        if not is_valid:
            print(f"NOT A VALID COG: {path}")
        for error in errors:
            print(f"> ERROR: {error}")
        for warning in warnings:
            print(f"> WARNING: {warning}")
    return is_valid


def data_asset_href(path: Path) -> str:
    """Return an Item-relative href for a file beneath DATA_DIR."""
    return f"../../../data/{path.relative_to(DATA_DIR).as_posix()}"


def add_file_extension(asset: pystac.Asset, path: Path) -> None:
    """Add required file:size and optional file:checksum fields to an asset."""
    asset.ext.add("file")
    asset.ext.file.size = path.stat().st_size
    asset.ext.file.checksum = utils.checksum.sha256_multihash(path)


def apply_leon_p1_extension(source: pystac.Item, target: pystac.Item) -> None:
    """
    Copy leon: and finance: fields from source onto target, and declare the extension schema.
    
    Looks for fields on `source` Item, and copies them to `target` Item.
    """
    for key, value in source.properties.items():
        if key.startswith(("leon:", "finance:")):
            target.properties[key] = value
    if LEON_P1_EXT_SCHEMA_URI not in target.stac_extensions:
        target.stac_extensions.append(LEON_P1_EXT_SCHEMA_URI)


def apply_raster_bands(
    asset: pystac.Asset,
    bands_metadata: list[dict],
    spatial_resolution: float,
) -> None:
    bands = asset.extra_fields.setdefault("bands", [])
    if len(bands) != len(bands_metadata):
        raise ValueError(
            f"Expected {len(bands_metadata)} bands, found {len(bands)}"
        )
    for band, metadata in zip(bands, bands_metadata):
        for key in ("name", "description", "unit", "data_type"):
            if key in metadata:
                band[key] = metadata[key]
        band["raster:spatial_resolution"] = spatial_resolution


def build_raster_item(spec: CollectionSpec, source: pystac.Item) -> pystac.Item:
    """
    Arguments:
        spec:
        source: The team's STAC Item from data/ from which to copy some metadata.
    """
    properties = source.properties
    tif_path = DATA_DIR / spec.data_path
    print(f"processing {tif_path}")
    is_cog = check_cog(tif_path)

    with rio.open(tif_path) as dataset:
        # we use rio-stac to scaffold a STAC Item
        # but rio-stac is hard-coded to older STAC extensions
        item = create_stac_item(
            source=dataset,
            id=source.id,
            input_datetime=source.common_metadata.start_datetime,
            asset_roles=["data"],
            asset_href=data_asset_href(tif_path),
            with_proj=True,
            with_raster=True,
            with_eo=False,
        )

    item = utils.migrate_stac_item.migrate_stac_item(item)
    item.datetime = None
    item.common_metadata.start_datetime = source.common_metadata.start_datetime
    item.common_metadata.end_datetime = source.common_metadata.end_datetime

    (asset,) = item.assets.values()

    if is_cog and asset.media_type == pystac.MediaType.GEOTIFF:
        asset.media_type = pystac.MediaType.COG

    # STAC-REC-05 - asset title, file:size, and file:checksum
    asset.title = tif_path.stem
    add_file_extension(asset, tif_path)

    spatial_resolution = properties.get("gsd", S2_SPATIAL_RESOLUTION_M)
    apply_raster_bands(
        asset,
        properties["raster:bands"],
        spatial_resolution,
    )
    apply_leon_p1_extension(source, item)
    return item


def geojson_geometry(
    path: Path,
) -> tuple[dict | None, list[float] | None]:
    """Return a geometry and bbox spanning all non-null GeoJSON geometries.

    Returns:
        A tuple containing the combined geometry in EPSG:4326 and its
        `[west, south, east, north]` bounding box.
    """
    frame = gpd.read_file(path)
    if frame.crs is None:
        raise ValueError(f"Missing CRS: {path}")

    geometry = frame.to_crs("EPSG:4326").geometry.union_all()
    if geometry.is_empty:
        return None, None

    return mapping(geometry), list(geometry.bounds)


def build_geojson_item(spec: CollectionSpec, source: pystac.Item) -> pystac.Item:
    """
    Arguments:
        spec:
        source: The team's STAC Item from data/ from which to copy some metadata.
    """
    json_path = DATA_DIR / spec.data_path
    print(f"processing {json_path}")
    geometry, bbox = geojson_geometry(json_path)

    item = pystac.Item(
        id=source.id,
        geometry=geometry,
        bbox=bbox,
        datetime=source.common_metadata.start_datetime,
        properties={},
    )
    item.datetime = None
    item.common_metadata.start_datetime = source.common_metadata.start_datetime
    item.common_metadata.end_datetime = source.common_metadata.end_datetime

    asset = pystac.Asset(
        href=data_asset_href(json_path),
        media_type=pystac.MediaType.GEOJSON,
        title=json_path.stem,
        roles=["data"],
    )
    item.add_asset("data", asset)
    add_file_extension(asset, json_path)
    apply_leon_p1_extension(source, item)
    return item


def copy_collection_thumbnail(collection_id: str) -> None:
    """Copy a collection thumbnail into its generated STAC directory."""
    src = THUMBNAILS_DIR / f"{collection_id}.png"
    out_path = STAC_DIR / collection_id / THUMBNAIL_NAME
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out_path)


def build_collection(spec: CollectionSpec) -> pystac.Collection:
    # load metadata from the team's STAC document
    _item = load_stac_from_data(spec.metadata_json)
    if not isinstance(_item, pystac.Item):
        raise TypeError

    properties = _item.properties
    if spec.data_path.endswith(".geojson"):
        item = build_geojson_item(spec, _item)
    else:
        item = build_raster_item(spec, _item)

    collection = pystac.Collection(
        id=spec.id,
        title=properties["title"],
        description=properties["description"],
        # spatial extent will be updated from the Items later
        extent=pystac.Extent(
            spatial=pystac.SpatialExtent([[-180.0, -90.0, 180.0, 90.0]]),
            temporal=pystac.TemporalExtent(
                [
                    [
                        _item.common_metadata.start_datetime,
                        _item.common_metadata.end_datetime,
                    ]
                ]
            ),
        ),
        license=LICENSE,
        keywords=KEYWORDS,
        providers=PROVIDERS,
    )

    # MUST contain at least one asset named `thumbnail` with `thumbnail` role
    copy_collection_thumbnail(spec.id)
    collection.add_asset(
        "thumbnail",
        pystac.Asset(
            href=f"./{THUMBNAIL_NAME}",
            media_type=pystac.MediaType.PNG,
            roles=["thumbnail"],
        ),
    )

    # REQUIRED A list of extension identifiers the Collection implements.
    # Must contain the following extensions: OSC, Scientific, Processing, Themes, CF
    collection.stac_extensions.append(utils.osc_ext.SCHEMA_URI_V1_0_1)
    collection.stac_extensions.append(utils.scientific_ext.SCHEMA_URI)
    collection.stac_extensions.append(utils.processing_ext.SCHEMA_URI)
    collection.stac_extensions.append(utils.themes_ext.SCHEMA_URI)
    collection.stac_extensions.append(utils.cf_ext.SCHEMA_URI)

    # OSC extension
    collection.extra_fields["osc:type"] = "product"  # I guess "product", not "project"
    collection.extra_fields["osc:status"] = "completed"
    collection.extra_fields["osc:project"] = OSC_PROJECT
    collection.extra_fields["osc:project_description"] = OSC_PROJECT_DESCRIPTION
    collection.extra_fields["osc:project_website"] = OSC_PROJECT_WEBSITE
    collection.extra_fields["osc:initiative"] = OSC_INITIATIVE
    collection.extra_fields["osc:contract-number"] = OSC_CONTRACT_NUMBER
    collection.extra_fields["osc:variables"] = list(spec.osc_variables)
    collection.extra_fields["osc:missions"] = OSC_MISSIONS

    # Scientific extension
    collection.extra_fields["sci:publications"] = SCIENTIFIC_PUBLICATIONS

    # Processing extension
    # "processing:" fields are not recognised on a Collection
    # so put in Collection summaries as well.
    collection.extra_fields["processing:datetime"] = PROCESSING_DATETIME.isoformat()
    collection.summaries.add("processing:datetime", [PROCESSING_DATETIME.isoformat()])
    # processing:version is optional

    # Themes extension
    collection.extra_fields["themes"] = THEMES

    # CF extension
    cf_parameters = list(spec.cf_parameters)
    collection.extra_fields["cf:parameter"] = cf_parameters

    # 🐛 cf extension v0.2.0 bug 🐛
    # json schema for collection summaries uses `oneOf`, not `anyOf`.
    # If it matches 2+ conditions it fails!
    # The workaround is to set "cf:parameter" on collection summaries as well.
    collection.summaries.add("cf:parameter", cf_parameters)

    collection.add_item(item)
    collection.update_extent_from_items()
    return collection


def stac_item_href(item: pystac.Item, parent_dir: str) -> str:
    """Path for each Item JSON when normalizing the STAC tree.

    Puts every item under an `items/` subfolder next
    to `collection.json`, named `{item.id}.json`.

    Args:
        item: The STAC Item
        parent_dir: Absolute directory of the parent Collection on disk

    Returns:
        Absolute path to `items/<item.id>.json` under `parent_dir`.
    """
    return os.path.join(parent_dir, "items", f"{item.id}.json")


def write_prr_collection(collection: pystac.Collection) -> None:
    """
    Downgrade the OSC extension from v1.0.1 to v1.0.0.
    Then write `collection.PRR.json` alongside `collection.json`.

    Does not mutate the collection passed in.
    """
    self_href = collection.get_self_href()
    if self_href is None:
        raise ValueError(f"{collection.id} has no self href")
    prr = collection.clone()
    utils.osc_ext.downgrade_osc_schema(prr)
    prr.save_object(
        include_self_link=False,
        dest_href=str(Path(self_href).with_name("collection.PRR.json")),
    )


def main() -> None:
    # clean up everything in STAC_DIR
    for path in STAC_DIR.glob("*"):
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()

    STAC_DIR.mkdir(parents=True, exist_ok=True)

    # root catalogue
    root = pystac.Catalog(
        id=CATALOG_ID,
        title=CATALOG_TITLE,
        description=CATALOG_DESCRIPTION,
        catalog_type=pystac.CatalogType.SELF_CONTAINED,
    )

    for spec in COLLECTION_SPECS:
        collection = build_collection(spec)
        root.add_child(collection)

    root.normalize_hrefs(
        str(STAC_DIR), strategy=CustomLayoutStrategy(item_func=stac_item_href)
    )
    root.validate_all()
    root.save()

    # now write a version of each Collection using the v1.0.0 OSC schema
    # which will be invalid against it's own schema
    # but this is required by the PRR specification
    for child in root.get_children():
        if isinstance(child, pystac.Collection):
            write_prr_collection(child)


if __name__ == "__main__":
    main()
