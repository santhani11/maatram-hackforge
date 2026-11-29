STAFF = {"X-Staff-Key": "test-staff-key"}


def alumnus(client, name="Meena R", email=None):
    response = client.post("/alumni", headers=STAFF, json={"name": name, "email": email})
    assert response.status_code == 201, response.text
    return response.json()


def career(client, alumnus_id, company, title="Engineer", start="2022-01-01", end=None, source="placement", **extra):
    body = {"company": company, "title": title, "start_date": start, "end_date": end, "source": source}
    body.update(extra)
    response = client.post(f"/alumni/{alumnus_id}/career", headers=STAFF, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_spellings_of_one_company_become_one_company(client):
    person = alumnus(client)
    for name in ["Acme Pvt. Ltd.", "ACME Private Limited", "acme"]:
        career(client, person["id"], name)
    companies = client.get("/companies", headers=STAFF).json()
    assert len(companies) == 1 and companies[0]["key"] == "acme"


def test_find_alumni_by_company_any_spelling(client):
    a = alumnus(client, "A")
    b = alumnus(client, "B")
    c = alumnus(client, "C")
    career(client, a["id"], "Acme Pvt Ltd")
    career(client, b["id"], "ACME Limited")
    career(client, c["id"], "Globex Corp.")
    found = client.get("/alumni?company=Acme Private Limited", headers=STAFF).json()
    assert sorted(x["name"] for x in found) == ["A", "B"]
    assert client.get("/alumni?company=Nobody", headers=STAFF).json() == []


def test_current_versus_past_employer(client):
    person = alumnus(client)
    career(client, person["id"], "Old Co", start="2021-01-01", end="2022-12-31")
    career(client, person["id"], "New Co", start="2023-01-01")
    assert client.get("/alumni?company=Old Co", headers=STAFF).json() == []
    ever = client.get("/alumni?company=Old Co&ever=true", headers=STAFF).json()
    assert [x["name"] for x in ever] == ["Meena R"]


def test_alias_merges_different_spellings(client):
    a = alumnus(client, "A")
    b = alumnus(client, "B")
    career(client, a["id"], "Tata Consultancy Services")
    career(client, b["id"], "TCS")
    assert [x["name"] for x in client.get("/alumni?company=TCS", headers=STAFF).json()] == ["B"]

    companies = {c["key"]: c["id"] for c in client.get("/companies", headers=STAFF).json()}
    merged = client.post(f"/companies/{companies['tata consultancy services']}/aliases",
                         headers=STAFF, json={"alias": "TCS"})
    assert merged.status_code == 200

    for query in ("TCS", "Tata Consultancy Services Ltd"):
        names = sorted(x["name"] for x in client.get(f"/alumni?company={query}", headers=STAFF).json())
        assert names == ["A", "B"]
    # a spelling added later goes to the same company
    career(client, alumnus(client, "C")["id"], "TCS Ltd")
    assert len(client.get("/alumni?company=tcs", headers=STAFF).json()) == 3


def test_profile_shows_current_role_history_and_source(client):
    person = alumnus(client)
    career(client, person["id"], "Old Co", title="Intern", start="2021-01-01", end="2021-12-31",
           source="self_reported")
    career(client, person["id"], "Acme Pvt Ltd", title="Engineer", start="2022-01-01", source="placement")
    profile = client.get(f"/alumni/{person['id']}/profile", headers=STAFF).json()
    assert profile["current"]["company"] == "Acme Pvt Ltd"
    assert profile["current"]["source"] == "placement"
    assert [e["title"] for e in profile["history"]] == ["Engineer", "Intern"]
    assert profile["history"][1]["source"] == "self_reported"


def test_ending_a_job_updates_the_profile(client):
    person = alumnus(client)
    entry = career(client, person["id"], "Acme", start="2022-01-01")
    changed = client.patch(f"/alumni/{person['id']}/career/{entry['entry_id']}", headers=STAFF,
                           json={"end_date": "2024-03-31"})
    assert changed.status_code == 200
    assert changed.json()["current"] is None
    assert changed.json()["history"][0]["end_date"] == "2024-03-31"


def test_late_entered_old_job_does_not_replace_the_current_one(client):
    person = alumnus(client)
    career(client, person["id"], "New Co", start="2024-01-01", occurred_at="2024-01-05T00:00:00")
    career(client, person["id"], "Old Co", start="2019-01-01", end="2020-12-31", occurred_at="2020-12-31T00:00:00")
    profile = client.get(f"/alumni/{person['id']}/profile", headers=STAFF).json()
    assert profile["current"]["company"] == "New Co"
    assert [e["company"] for e in profile["history"]] == ["New Co", "Old Co"]


def test_bad_input_is_rejected(client):
    person = alumnus(client)
    backwards = client.post(f"/alumni/{person['id']}/career", headers=STAFF, json={
        "company": "Acme", "title": "X", "start_date": "2024-01-01", "end_date": "2023-01-01", "source": "referral"})
    assert backwards.status_code == 422
    bad_source = client.post(f"/alumni/{person['id']}/career", headers=STAFF, json={
        "company": "Acme", "title": "X", "start_date": "2024-01-01", "source": "rumour"})
    assert bad_source.status_code == 422
    blank = client.post(f"/alumni/{person['id']}/career", headers=STAFF, json={
        "company": "  ...  ", "title": "X", "start_date": "2024-01-01", "source": "referral"})
    assert blank.status_code == 422
    assert client.get("/alumni/999/profile", headers=STAFF).status_code == 404


def test_alumni_endpoints_need_the_staff_key(client):
    assert client.get("/alumni").status_code == 401
    assert client.post("/alumni", json={"name": "X"}).status_code == 401
