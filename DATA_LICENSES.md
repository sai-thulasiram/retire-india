# Data sources and licences

| Data | Source | Licence | Attribution shown on site |
| --- | --- | --- | --- |
| Daily city AQI | CPCB AQI bulletins, compiled by [UrbanEmissions.info](https://github.com/urbanemissions-info/AQI_bulletins) | GODL-India (data); parser code GPL-3.0 (not redistributed here) | Method page and every town page |
| Daily station AQI, for days after the bulletin archive ends | CPCB, compiled by [Vonter/india-cpcb-aqi](https://github.com/Vonter/india-cpcb-aqi) | ODbL 1.0 | Method page and town pages that use it |
| City coordinates, population | [GeoNames](https://www.geonames.org/) via `geonamescache` | CC BY 4.0 | Method page, town page |
| CPCB city to state | [Vonter/india-cpcb-aqi](https://github.com/Vonter/india-cpcb-aqi) station list | ODbL 1.0 | Method page; `pipeline/data/manual/cpcb_city_state.csv` keeps the ODbL notice |
| District crime (2023–2024) and district population (Census 2011) | NCRB *Crime in India* district layers via Esri India Living Atlas, compiled by [hahaharshil/india-crime-atlas](https://github.com/hahaharshil/india-crime-atlas); only derived rates and a town→district lookup are stored here | Government of India data; the compilation repo has no licence file, so this project keeps only figures derived from NCRB/Census and credits the compiler | Method page and every town page |
| 2011 district boundaries, used to match split districts to their 2011 population | [datameet/maps](https://github.com/datameet/maps) | CC BY 2.5 India | Not shown on the site; `pipeline/data/manual/district_units.csv` is derived from it |
| Census 2011 population recounted for Andhra Pradesh's 26 districts | Government of Andhra Pradesh, 2022 reorganisation, via [Wikipedia](https://en.wikipedia.org/wiki/List_of_districts_of_Andhra_Pradesh) | CC BY-SA 4.0 | Method page |
| Climate | [Open-Meteo](https://open-meteo.com/) historical API (ERA5) | CC BY 4.0; free tier is non-commercial | Method page |
| Hospitals | OpenStreetMap, [Geofabrik](https://download.geofabrik.de/asia/india.html) India extract | ODbL 1.0 | Method page; map attribution |
| Base map (production) | [OpenFreeMap](https://openfreemap.org/) tiles, OpenStreetMap data | ODbL / free to use | Map attribution |

Check before going commercial: Open-Meteo's free API is for non-commercial use; a paid plan or self-hosting is needed if the site earns money.
