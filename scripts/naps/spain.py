import json
from amme_open_data.utils.download import Download
from amme_open_data.utils.xml import xml_to_json
from amme_open_data.utils.serialize import default_serializer
from amme_open_data.mappers.naps.spain import parse_nap_data


URL = "https://infocar.dgt.es/datex2/v3/miterd/EnergyInfrastructureTablePublication/electrolineras.xml"
PATH = "data/raw/electrolineras.xml"
OUTPUT_PATH = "data/naps/spain/locations.json"
FORCE_DOWNLOAD = False
DOWNLOAD_TIMEOUT = 60
DOWNLOAD_RETRIES = 5


def update_locations():

    # Download XML from spanish NAP:
    Download(
        url=URL,
        path=PATH,
        timeout=DOWNLOAD_TIMEOUT,
        retries=DOWNLOAD_RETRIES,
    ).download(force=FORCE_DOWNLOAD)

    # Convert to JSON:
    path_json = xml_to_json(PATH, force_if_exists=FORCE_DOWNLOAD)

    # Convert to OPCI format:
    container = parse_nap_data(path_json=path_json)

    # Serialize and store:
    with open(OUTPUT_PATH, "w", encoding="utf-8") as fp:
        json.dump(
            container, fp, default=default_serializer, indent=2, ensure_ascii=False
        )


if __name__ == "__main__":
    update_locations()
