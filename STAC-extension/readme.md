# LEON Nature-Finance STAC extension schema

`leon-nature-finance-extension.schema.json` defines the `leon:` and `finance:` fields used in the LEON Pilot 1 (P1) STAC metadata.

## Source

The schema was delivered by the LEON P1 project team in the zip file `1. Data_shared_Feb2026.zip`.

## Modifications

### Enums

| Field | Value added |
|---|---|
| `leon:method_family` | `anomaly_and_hotspot_detection` |
| `leon:signal_type` | `hotspot_persistence` |

The delivered Item `P1_AnnualHotspotPersistence 2025_v1.json` uses `leon:method_family: "anomaly_and_hotspot_detection"` and `leon:signal_type: "hotspot_persistence"`.
The original extension schema did not allow either value, so the Item failed validation.
The schema was changed to match the delivered metadata, rather than changing the project team's metadata.

### `$id`

In the original extension schema, the `$id` was the relative filename `leon-nature-finance-extension.schema.json`. 
It is now the canonical URL for the schema at git tag `v0.1.0`:

```
https://raw.githubusercontent.com/Assimila/LEON-P1/v0.1.0/STAC-extension/leon-nature-finance-extension.schema.json
```
