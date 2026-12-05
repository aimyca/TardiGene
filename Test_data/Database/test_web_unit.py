from tardigene import web

# Vérifier _normalize_assembly()
def test_normalize_assembly():

    result = web._normalize_assembly(
        source="NCBI",
        species="Hypsibius exemplaris",
        accession="GCA_002082055.1",
        assembly_name="nHd_3.1",
        assembly_level="Scaffold",
        size=104154999,
        release_date="2017-04-07",
        bioproject="PRJNA360553"
    )

    assert result["source"] == "NCBI"
    assert result["species"] == "Hypsibius exemplaris"
    assert result["accession"] == "GCA_002082055.1"
    assert result["assembly_name"] == "nHd_3.1"
    assert result["assembly_level"] == "Scaffold"
    assert result["size"] == 104154999
    assert result["release_date"] == "2017-04-07"
    assert result["bioproject"] == "PRJNA360553"
    assert result["files"] == {"fna": [], "gff": [], "faa": []}
    assert result["extra"] == {}




# vérifier la construction du chemin FTP NCB
def test_ncbi_ftp_path():

    result = web._ncbi_ftp_path(
        "GCA_002082055.1",
        "nHd_3.1"
    )

    assert result == (
        "/genomes/all/GCA/002/082/055/"
        "GCA_002082055.1_nHd_3.1"
    )



# vérifier _request_json(). Simule une réponse de l'API NCBI pour vérifier que la fonction récupère correctement les données JSON
def test_request_json(monkeypatch):

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"reports": [{"accession": "GCA_002082055.1"}]}

    def fake_get(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr(web.requests, "get", fake_get)

    result = web._request_json("https://example.com/api")

    assert result == {
        "reports": [{"accession": "GCA_002082055.1"}]
    }



# vérifier la gestion d'une erreur HTTP.
def test_request_json_http_error(monkeypatch):

    class FakeResponse:
        def raise_for_status(self):
            raise web.requests.HTTPError("404 Not Found")

    def fake_get(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr(web.requests, "get", fake_get)

    try:
        web._request_json("https://example.com/api")
        assert False, "Une erreur HTTP aurait dû être déclenchée"

    except web.requests.HTTPError:
        pass



# Vérifier search_ncbi() : si la fonction transforme correctement les résultats reçus de l'API NCBI en une liste d'assemblages structurés.
def test_search_ncbi(monkeypatch):

    fake_data = {
        "reports": [
            {
                "accession": "GCA_002082055.1",
                "organism": {
                    "organism_name": "Hypsibius exemplaris"
                },
                "assembly_info": {
                    "assembly_name": "nHd_3.1",
                    "assembly_level": "Scaffold",
                    "release_date": "2017-04-07",
                    "bioproject_accession": "PRJNA360553"
                },
                "assembly_stats": {
                    "total_sequence_length": 104154999
                }
            }
        ]
    }

    monkeypatch.setattr(web, "_request_json", lambda url: fake_data)

    result = web.search_ncbi("Hypsibius exemplaris")

    assert len(result) == 1
    assert result[0]["source"] == "NCBI"
    assert result[0]["species"] == "Hypsibius exemplaris"
    assert result[0]["accession"] == "GCA_002082055.1"
    assert result[0]["assembly_name"] == "nHd_3.1"
    assert result[0]["assembly_level"] == "Scaffold"
    assert result[0]["size"] == 104154999
    assert result[0]["bioproject"] == "PRJNA360553"



# vérifier la récupération d'un assemblage NGDC.
def test_search_ngdc(monkeypatch):

    fake_data = {
        "organism": "Hypsibius exemplaris",
        "assemblyAccession": "GWHXXXX",
        "assemblyName": "test_assembly",
        "assemblyLevel": "Scaffold",
        "releaseTime": "2024-01-01",
        "bioprojectAccession": "PRJNA123456",
        "ftpPathDna": "https://example.com/genome.fna.gz",
        "ftpPathGff": "https://example.com/genome.gff.gz",
        "ftpPathProtein": "https://example.com/protein.faa.gz"
    }

    monkeypatch.setattr(
        web,
        "_request_json",
        lambda url: fake_data
    )

    result = web.search_ngdc("GWHXXXX")

    assert len(result) == 1
    assert result[0]["source"] == "NGDC-CNCB"
    assert result[0]["species"] == "Hypsibius exemplaris"
    assert result[0]["accession"] == "GWHXXXX"
    assert result[0]["assembly_name"] == "test_assembly"
    assert result[0]["assembly_level"] == "Scaffold"
    assert result[0]["bioproject"] == "PRJNA123456"
    assert result[0]["files"]["fna"] == [
        "https://example.com/genome.fna.gz"
    ]





# vérifier la recherche d'une espèce dans Ensembl.
def test_search_ensembl(monkeypatch):

    def fake_request_json(url, params=None):

        if "/info/species" in url:
            return {
                "species": [
                    {
                        "name": "hypsibius_exemplaris",
                        "display_name": "Hypsibius exemplaris",
                        "taxon_id": 207258,
                        "division": "EnsemblMetazoa"
                    }
                ]
            }

        if "/info/assembly/" in url:
            return {
                "assembly_accession": "GCA_002082055.1",
                "assembly_name": "nHd_3.1",
                "assembly_level": "Scaffold",
                "assembly_date": "2017-04-07"
            }

    monkeypatch.setattr(web, "_request_json", fake_request_json)

    monkeypatch.setattr(
        web,
        "_ensembl_file_urls",
        lambda species: (
            {"fna": [], "gff": [], "faa": []},
            {}
        )
    )

    result = web.search_ensembl("Hypsibius exemplaris")

    assert len(result) == 1
    assert result[0]["source"] == "Ensembl Metazoa"
    assert result[0]["species"] == "Hypsibius exemplaris"
    assert result[0]["accession"] == "GCA_002082055.1"
    assert result[0]["assembly_name"] == "nHd_3.1"
    assert result[0]["assembly_level"] == "Scaffold"




# vérifier que les résultats des différentes bases sont correctement regroupés.
def test_search_external_databases(monkeypatch):

    ncbi_result = [{"source": "NCBI", "accession": "GCA_001"}]
    ensembl_result = [{"source": "Ensembl Metazoa", "accession": "GCA_002"}]
    ngdc_result = [{"source": "NGDC-CNCB", "accession": "GWH001"}]

    monkeypatch.setattr(
        web, "search_ncbi", lambda species: ncbi_result
    )

    monkeypatch.setattr(
        web, "search_ensembl", lambda species: ensembl_result
    )

    monkeypatch.setattr(
        web, "search_ngdc", lambda accession: ngdc_result
    )

    result = web.search_external_databases(
        "Hypsibius exemplaris",
        ngdc_accession="GWH001"
    )

    assert len(result["assemblies"]) == 3

    assert result["assemblies"] == (
        ncbi_result + ensembl_result + ngdc_result
    )

    assert result["errors"] == {}



# Inspection FTP NCBI (_inspect_ncbi) : simule un serveur FTP contenant plusieurs fichiers génomiques et vérifie que la fonction identifie correctement les fichiers FNA, GFF et FAA.
def test_inspect_ncbi(monkeypatch):

    class FakeFTP:

        def __init__(self, host, timeout):
            pass

        def login(self):
            pass

        def cwd(self, path):
            pass

        def nlst(self):
            return [
                "GCA_002082055.1_nHd_3.1_genomic.fna.gz",
                "GCA_002082055.1_nHd_3.1_genomic.gff.gz",
                "GCA_002082055.1_nHd_3.1_protein.faa.gz"
            ]

        def quit(self):
            pass

    monkeypatch.setattr(web.ftplib, "FTP", FakeFTP)

    assembly = {
        "accession": "GCA_002082055.1",
        "assembly_name": "nHd_3.1"
    }

    result = web._inspect_ncbi(assembly)

    assert len(result["fna"]) == 1
    assert len(result["gff"]) == 1
    assert len(result["faa"]) == 1

    assert result["feature_count_data"] is None



# Refus d'une URL non autorisée (_download_file) : vérifie que la fonction refuse un téléchargement provenant d'un domaine non autorisé.
def test_download_file_rejects_unauthorized_url(monkeypatch):

    monkeypatch.setattr(
        web,
        "is_allowed_url",
        lambda url: False
    )

    try:
        web._download_file(
            "https://example.com/genome.fna.gz",
            "genome.fna.gz"
        )

        assert False, "Une URL non autorisée aurait dû être refusée"

    except ValueError as error:
        assert str(error) == "URL de téléchargement non autorisée."

# if __name__ == "__main__":
#     test_normalize_assembly()
#     test_ncbi_ftp_path()
#     test_request_json(monkeypatch)
#     test_request_json_http_error(monkeypatch)
#     test_search_ncbi(monkeypatch)
#     test_search_ngdc(monkeypatch)
#     test_search_ensembl(monkeypatch)
#     test_search_external_databases(monkeypatch)
#     test_inspect_ncbi(monkeypatch)
#     test_download_file_rejects_unauthorized_url(monkeypatch)
