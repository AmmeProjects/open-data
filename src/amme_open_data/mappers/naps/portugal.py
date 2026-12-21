import json
from datetime import datetime, timezone

import yaml

from amme_open_data.api.container import DataContainer
from amme_open_data.api.entities.cpo import CPO
from amme_open_data.api.ocpi import (
    EVSE,
    Capabilities,
    Connector,
    ConnectorFormats,
    ConnectorStandards,
    GeoLocation,
    Location,
    PowerTypes,
)
from amme_open_data.conversion.datex2 import (
    DatexCapabilities,
    DatexConnectorFormats,
    DatexConnectorStandards,
    DatexPowerTypes,
)
from amme_open_data.utils.strings import remove_spaces


_DEFAULT_NS = {
    "loc_ref": ("http://datex2.eu/schema/3/locationReferencing", "ns3"),
    "loc_ext": ("http://datex2.eu/schema/3/locationExtension", "ns4"),
    "facilities": ("http://datex2.eu/schema/3/facilities", "ns5"),
    "energy": ("http://datex2.eu/schema/3/energyInfrastructure", "ns6"),
}


def _resolve_namespaces(root: dict) -> dict[str, str]:
    uri_to_prefix = {
        uri: key.split(":", 1)[1]
        for key, uri in root.items()
        if key.startswith("@xmlns:")
    }
    return {
        name: uri_to_prefix.get(uri, default)
        for name, (uri, default) in _DEFAULT_NS.items()
    }


def _default_namespaces() -> dict[str, str]:
    return {name: default for name, (_, default) in _DEFAULT_NS.items()}


def parse_connector(doc, ns: dict[str, str] | None = None) -> Connector:
    ns = ns or _default_namespaces()
    en = ns["energy"]
    datex_standard = DatexConnectorStandards(doc[f"{en}:connectorType"])
    datex_format = DatexConnectorFormats(doc[f"{en}:connectorFormat"])
    power_type = DatexPowerTypes(doc[f"{en}:chargingMode"])
    return Connector(
        id="",
        standard=ConnectorStandards[datex_standard.name],
        format=ConnectorFormats[datex_format.name],
        power_type=PowerTypes[power_type.name],
        max_voltage=int(float(doc[f"{en}:voltage"]))
        if f"{en}:voltage" in doc
        else None,
        max_amperage=int(float(doc[f"{en}:maximumCurrent"]))
        if f"{en}:maximumCurrent" in doc
        else None,
        max_electric_power=int(float(doc[f"{en}:maxPowerAtSocket"]))
        if f"{en}:maxPowerAtSocket" in doc
        else None,
        last_updated="",
    )


def parse_evse(doc, ns: dict[str, str] | None = None) -> EVSE:
    ns = ns or _default_namespaces()
    en = ns["energy"]
    fac = ns["facilities"]
    connectors = doc.get(f"{en}:connector", [])
    if not isinstance(connectors, list):
        connectors = [connectors]

    return EVSE(
        uid=doc["@id"],
        evse_id=doc[f"{fac}:externalIdentifier"]
        if f"{fac}:externalIdentifier" in doc
        else doc["@id"],
        status="UNKNOWN",
        capabilities=[],
        connectors=[parse_connector(conn, ns=ns) for conn in connectors],
        last_updated="",
    )


def _get_lang_text(node: dict | None, default: str = "") -> str:
    if not isinstance(node, dict):
        return default
    value = node.get("values", {}).get("value", {})
    if isinstance(value, list):
        value = value[0] if value else {}
    if not isinstance(value, dict):
        return default
    return value.get("#text") or default


def parse_location(doc, ns: dict[str, str] | None = None) -> Location:
    ns = ns or _default_namespaces()
    en = ns["energy"]
    fac = ns["facilities"]
    lr = ns["loc_ref"]
    le = ns["loc_ext"]

    operator_doc = doc.get(f"{fac}:operator") or {}
    operator_id = operator_doc.get("@id", "")
    party_id = operator_id

    facility_address = (
        doc.get(f"{fac}:locationReference", {})
        .get(f"{lr}:_locationReferenceExtension", {})
        .get(f"{lr}:facilityLocation", {})
        .get(f"{le}:address", {})
    )
    address_line = facility_address.get(f"{le}:addressLine", {})
    if isinstance(address_line, list):
        address_line = address_line[0] if address_line else {}
    address = _get_lang_text(address_line.get(f"{le}:text"))
    city = _get_lang_text(facility_address.get(f"{le}:city"))
    state = None  # Not present in example
    postal_code = facility_address.get(f"{le}:postcode") or ""
    country_code = facility_address.get(f"{le}:countryCode", "PT")

    coordinates = doc[f"{fac}:locationReference"][f"{lr}:pointByCoordinates"][
        f"{lr}:pointCoordinates"
    ]
    latitude = float(coordinates[f"{lr}:latitude"])
    longitude = float(coordinates[f"{lr}:longitude"])

    evses = doc[f"{en}:energyInfrastructureStation"][f"{en}:refillPoint"]
    if not isinstance(evses, list):
        evses = [evses]

    last_updated = (
        datetime.fromisoformat(doc[f"{fac}:lastUpdated"].replace("Z", "+00:00"))
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )
    location = Location(
        country_code=country_code,
        party_id=party_id,
        id=doc["@id"],
        publish=True,
        name=doc["@id"],
        address=address,
        city=city,
        postal_code=postal_code,
        state=state,
        country=country_code,
        coordinates=GeoLocation(
            latitude=latitude,
            longitude=longitude,
        ),
        parking_type=None,
        evses=[parse_evse(pt, ns=ns) for pt in evses],
        operator=_get_lang_text(operator_doc.get(f"{fac}:name")),
        opening_times=None,
        last_updated=last_updated,
    )

    capabilities = doc[f"{en}:energyInfrastructureStation"].get(
        f"{en}:authenticationAndIdentificationMethods", []
    )
    if isinstance(capabilities, str):
        capabilities = [capabilities]

    parsed_capabilities = []
    for c in capabilities:
        try:
            cap = Capabilities[DatexCapabilities(c).name]
            if cap not in parsed_capabilities:
                parsed_capabilities.append(cap)
        except (ValueError, KeyError):
            pass

    for evse in location.evses:
        evse.capabilities = list(parsed_capabilities)
        evse.last_updated = location.last_updated
        for i, connector in enumerate(evse.connectors):
            connector.id = "*".join([evse.evse_id, str(i)])
            connector.last_updated = evse.last_updated

    return location


def parse_nap_data(path_json) -> DataContainer:

    # Extract payload:
    with open(path_json, "r", encoding="utf-8") as json_fp:
        data_dict = json.load(json_fp)
    field_payload = list(data_dict.keys())[0]
    data_dict = data_dict[field_payload]
    ns = _resolve_namespaces(data_dict)
    en = ns["energy"]

    # Extract stations from infrastructure table:
    egilocations = data_dict[f"{en}:energyInfrastructureTable"][
        f"{en}:energyInfrastructureSite"
    ]
    print("Locations found:", len(egilocations))

    # Transform to OCPI locations:
    locations = [parse_location(loc, ns=ns) for loc in egilocations]

    # Put data into container
    container = DataContainer(
        data=locations, timestamp=datetime.now(tz=timezone.utc).isoformat()
    )

    return container


def extract_cpos(path_json, mapping_path=None) -> list[CPO]:
    """
    Extracts a unique list of CPOs and their metadata from the Portuguese NAP JSON.
    Allows passing a mapping_path to a JSON file to manually enrich CPO data.
    """
    # Extract payload:
    with open(path_json, "r", encoding="utf-8") as json_fp:
        data_dict = json.load(json_fp)

    # Load CPO mapping if provided
    cpo_mapping = {}
    if mapping_path:
        with open(mapping_path, "r", encoding="utf-8") as map_fp:
            data = yaml.safe_load(map_fp)
            cpo_mapping = {item["id"]: item for item in data.get("cpos", [])}

    field_payload = list(data_dict.keys())[0]
    data_dict = data_dict[field_payload]
    ns = _resolve_namespaces(data_dict)
    en = ns["energy"]
    fac = ns["facilities"]
    lr = ns["loc_ref"]
    le = ns["loc_ext"]

    egilocations = data_dict.get(f"{en}:energyInfrastructureTable", {}).get(
        f"{en}:energyInfrastructureSite", []
    )

    cpos = {}
    for doc in egilocations:
        operator_doc = doc.get(f"{fac}:operator")
        if not operator_doc:
            continue

        operator_id = operator_doc.get("@id")
        if not operator_id:
            continue

        # Infer external operator ID (for CPO register)
        evses = doc[f"{en}:energyInfrastructureStation"].get(f"{en}:refillPoint", [])
        if not isinstance(evses, list):
            evses = [evses]
        if not evses:
            continue
        evse_id = next(
            (
                evse[f"{fac}:externalIdentifier"]
                for evse in evses
                if f"{fac}:externalIdentifier" in evse
            ),
            evses[0].get("@id", ""),
        )
        parts = evse_id.replace("-", "*").split("*")
        operator_id_external = parts[1] if len(parts) > 1 else operator_id

        # Determine the name: check mapping first
        mapped_cpo = cpo_mapping.get(operator_id, {})

        name = _get_lang_text(operator_doc.get(f"{fac}:name"))

        # If CPO already exists, check if we can update the name (some stations have more detailed operator names than others)
        if operator_id in cpos and len(name) > len(cpos[operator_id].name):
            cpos[operator_id].name = name
            continue

        country_code = (
            doc.get(f"{fac}:locationReference", {})
            .get(f"{lr}:_locationReferenceExtension", {})
            .get(f"{lr}:facilityLocation", {})
            .get(f"{le}:address", {})
            .get(f"{le}:countryCode")
        )

        website = operator_doc.get(f"{fac}:linkToGeneralInformation")
        vat_id = operator_doc.get(f"{fac}:vatIdentificationNumber")

        telephone = None
        org_unit = operator_doc.get(f"{fac}:organisationUnit")
        if org_unit:
            contact = org_unit.get(f"{fac}:contactInformation")
            if contact:
                telephone = contact.get(f"{fac}:telephoneNumber")

        # --- ENRICHMENT ---
        # Get display name and parent_id
        display_name = mapped_cpo.get("display_name")
        parent_id = mapped_cpo.get("parent_id")
        vat_id = mapped_cpo.get("vat_id") or vat_id
        if vat_id is not None:
            vat_id = str(vat_id)
        website = mapped_cpo.get("website") or website
        telephone = mapped_cpo.get("telephone") or telephone
        # --- END OF ENRICHMENT ---

        cpos[operator_id] = CPO(
            id=operator_id,
            id_ext=operator_id_external,
            name=name,
            display_name=display_name,
            country_code=country_code,
            website=website,
            vat_id=remove_spaces(vat_id),
            telephone=remove_spaces(telephone),
            parent_id=parent_id,
        )

    # Merge CPOs from mapping that are missing from NAP data (external source)
    for cpo_id, mapped in cpo_mapping.items():
        if cpo_id not in cpos:
            cpos[cpo_id] = CPO(
                id=cpo_id,
                id_ext=mapped.get("id_ext", ""),
                name=mapped.get("name", cpo_id),
                display_name=mapped.get("display_name"),
                country_code=mapped.get("country_code", "PT"),
                website=mapped.get("website"),
                vat_id=mapped.get("vat_id"),
                telephone=mapped.get("telephone"),
                parent_id=mapped.get("parent_id"),
            )

    # Order CPOs by ID and return as list
    cpos = dict(sorted(cpos.items(), key=lambda item: item[0]))

    return list(cpos.values())
