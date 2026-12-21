import json
import logging

from amme_open_data.mappers.naps.portugal import extract_cpos, parse_nap_data
from amme_open_data.utils.download import Download
from amme_open_data.utils.serialize import default_serializer
from amme_open_data.utils.xml import xml_to_json

URL = "https://pgm.mobie.pt/integration/nap/evChargingInfra"
PATH = "data/raw/portugal_mobie_static.xml"
OUTPUT_PATH = "data/naps/portugal/locations.json"
CPO_OUTPUT_PATH = "data/naps/portugal/cpos.json"
FORCE_DOWNLOAD = True
DOWNLOAD_TIMEOUT = 60
DOWNLOAD_RETRIES = 5

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def update_locations():

    # Download XML from Portuguese NAP:
    Download(
        url=URL,
        path=PATH,
        timeout=DOWNLOAD_TIMEOUT,
        retries=DOWNLOAD_RETRIES,
    ).download(force=FORCE_DOWNLOAD)

    # Convert to JSON:
    path_json = xml_to_json(PATH, force_if_exists=FORCE_DOWNLOAD)

    # Convert to OCPI format:
    container = parse_nap_data(path_json=path_json)

    # Extract and store CPO register:
    cpos = extract_cpos(
        path_json=path_json, mapping_path="data/naps/portugal/cpo_enrichement_data.yml"
    )

    # Store locations:
    with open(OUTPUT_PATH, "w", encoding="utf-8") as fp:
        str_out = json.dumps(
            container, default=default_serializer, indent=2, ensure_ascii=False
        )
        fp.write(str_out + "\n")  # Ensure newline at end of file

    # Store CPO register:
    with open(CPO_OUTPUT_PATH, "w", encoding="utf-8") as fp:
        str_out = json.dumps(
            cpos, default=default_serializer, indent=2, ensure_ascii=False
        )
        fp.write(str_out + "\n")  # Ensure newline at end of file


if __name__ == "__main__":
    update_locations()
