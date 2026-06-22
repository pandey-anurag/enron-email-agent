import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=False)
def test_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("db.database.DB_PATH", db_path)
    from db.database import init_db, get_connection
    init_db()
    conn = get_connection()
    conn.execute(
        "INSERT INTO files VALUES ('file-001','sample.pdf','pdf','tests/fixtures/sample.pdf',NULL,1024,NULL,NULL)"
    )
    conn.execute(
        "INSERT INTO email_index VALUES "
        "('em-001','file-001','sender@ff.de','[\"logistics@ff.de\"]',"
        "'Re: Order 10248','2024-01-01','thread-001','[10248]','[\"file-001\"]')"
    )
    conn.execute(
        "INSERT INTO chat_threads VALUES "
        "('chat-001','file-001','[\"customer@acme.com\",\"agent@ff.de\"]',"
        "'delivery_issue',2,'2024-01-01','2024-01-01')"
    )
    conn.execute(
        "INSERT INTO orders VALUES (10248,'VINET',5,'1996-07-04','1996-08-01',"
        "'1996-07-16',3,32.38,'Vins et alcools','59 rue','Reims','France')"
    )
    conn.execute("INSERT INTO shippers VALUES (3,'Federal Shipping','503-555-9931')")
    conn.execute("INSERT INTO suppliers VALUES (1,'Exotic Liquids','Charlotte Cooper','UK','(171) 555-2222')")
    conn.execute(
        "INSERT INTO shipments VALUES ('s-001','Paris','London','FastFreight',"
        "'Standard','Delivered',2.0,'2024-01-01','2024-01-03','2024-01-05','Electronics',10,1500.0)"
    )
    conn.execute(
        "INSERT INTO bills_of_lading VALUES ('b-001','FreightCo','AcmeCorp',"
        "'Electronic Components','Hamburg','Rotterdam',2500.0,'file-001')"
    )
    conn.commit()
    conn.close()
    return db_path


@pytest.fixture
def client(test_db):
    from api.main import app
    return TestClient(app)
