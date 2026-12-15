import hashlib
import json
import sqlite3

import pytest

from features.channel_mapping.adapters.profile_files import ProfileFileError, read_profiles, write_profiles
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.domain.sources import TransportKind

P = MappingProfile("Perforación", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])


def test_v4_file_round_trip(tmp_path):
    path = tmp_path / "perfiles.json"
    write_profiles(path, [P])
    assert read_profiles(path).profiles == [P]


def test_legacy_json(tmp_path):
    path = tmp_path / "General_mappings.json"
    path.write_text(json.dumps({"version": "2.0", "tab_name": "General", "channels": [
        {"channel": "0110", "mnemonic": "DMEA", "uom": "m", "index_role": "depth"},
        {"channel": "0113", "mnemonic": "ROPA", "uom": "m/h", "offset": 0.0}]}), encoding="utf-8")
    result = read_profiles(path)
    assert [p.name for p in result.profiles] == ["General"]
    assert result.profiles[0].index_code == "0110" and result.profiles[0].channels[0].code == "0113"


def test_legacy_csv(tmp_path):
    path = tmp_path / "Perforacion.csv"
    path.write_text("﻿channel,source_channel,mnemonic,uom,description,index_role,offset\n"
                    "0110,,DMEA,m,Profundidad,depth,0\n0113,,ROPA,ft/hr,ROP,,0\n", encoding="utf-8")
    result = read_profiles(path)
    assert result.profiles[0].name == "Perforacion" and result.profiles[0].channels[0].unit == "ft/h"


def make_legacy_db(path):
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE wits0_connections (id INTEGER PRIMARY KEY, name TEXT, type TEXT, host TEXT, port INTEGER,
            bind_host TEXT, serial_port TEXT, baudrate INTEGER, parity TEXT, bytesize INTEGER, stopbits INTEGER,
            status TEXT, is_active INTEGER);
        CREATE TABLE connection_tabs (id INTEGER PRIMARY KEY, connection_id INTEGER, tab_name TEXT, tab_order INTEGER);
        CREATE TABLE channel_mappings (id INTEGER PRIMARY KEY, connection_id INTEGER, tab_name TEXT,
            raw_mnemonic TEXT, source_raw_mnemonic TEXT, witsml_channel TEXT, uom TEXT, description TEXT,
            offset REAL, is_index INTEGER, depth_index TEXT, time_index TEXT, enabled INTEGER);
        INSERT INTO wits0_connections VALUES (1,'Equipo 12','TCP/IP Cliente','10.0.0.20',1153,'0.0.0.0','COM1',9600,'N',8,1,'Detenido',0);
        INSERT INTO wits0_connections VALUES (2,'Cromatógrafo','Serial RS-232','','0','0.0.0.0','COM4',19200,'E',7,1,'Detenido',0);
        INSERT INTO connection_tabs VALUES (1,1,'Perforación',0),(2,1,'Lodos',1),(3,2,'General',0);
        INSERT INTO channel_mappings VALUES
          (1,1,'Perforación','0110',NULL,'DMEA','m','',0,1,'Present','Not Present',1),
          (2,1,'Perforación','0113',NULL,'ROPA','m/h','',0,0,'Not Present','Not Present',1),
          (3,1,'Lodos','0110',NULL,'DMEA','m','',0,1,'Present','Not Present',1),
          (4,1,'Lodos','0131',NULL,'MDOA','g/cm3','',0,0,'Not Present','Not Present',1),
          (5,2,'General','0199',NULL,'TIME','s','',0,1,'Not Present','Date Time',1),
          (6,2,'General','1210',NULL,'METH','%','',0,0,'Not Present','Not Present',0);
    """)
    con.commit()
    con.close()


def test_legacy_database(tmp_path):
    db = tmp_path / "sentinel_store.db"
    make_legacy_db(db)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    result = read_profiles(db)
    assert [p.name for p in result.profiles] == ["Equipo 12 · Perforación", "Equipo 12 · Lodos",
                                                 "Cromatógrafo · General"]
    assert result.profiles[2].is_time and result.profiles[2].channels[0].enabled is False
    tcp, serial = result.sources
    assert (tcp.name, tcp.kind, tcp.host, tcp.profile_name) == ("Equipo 12", TransportKind.TCP_CLIENT, "10.0.0.20",
                                                               "Equipo 12 · Perforación")
    assert (serial.kind, serial.serial_port, serial.baudrate, serial.bytesize, serial.parity) == \
        (TransportKind.SERIAL, "COM4", 19200, 7, "E")
    assert tcp.destinations == [] and any("destinos" in n for n in result.notes)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before  # solo lectura


@pytest.mark.parametrize("name,content", [("x.json", "{no es json"), ("x.json", '{"a": 1}'), ("x.txt", "hola")])
def test_invalid_files(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ProfileFileError):
        read_profiles(path)


def test_not_a_legacy_database(tmp_path):
    db = tmp_path / "otra.db"
    sqlite3.connect(db).execute("CREATE TABLE t (x)").connection.close()
    with pytest.raises(ProfileFileError, match="cliente anterior"):
        read_profiles(db)
