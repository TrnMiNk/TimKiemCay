"""Open SQL Server using the connection string configured for this session."""
import os


def connect():
    connection_string = os.environ.get("TREE_SQLSERVER_CONNECTION", "").strip()
    if not connection_string:
        raise ValueError("Hãy đặt TREE_SQLSERVER_CONNECTION theo hướng dẫn trong README.md.")
    import pyodbc

    return pyodbc.connect(connection_string, timeout=5, autocommit=False)


def fetch_png(db, image_id):
    row = db.execute("SELECT png FROM dbo.tree_image WHERE image_id = ?", image_id).fetchone()
    return bytes(row[0]) if row else None


def lock_catalog(cursor):
    cursor.execute("""
        SET NOCOUNT ON;
        SET XACT_ABORT ON;
        IF @@TRANCOUNT = 0 BEGIN TRANSACTION;
        DECLARE @result INT;
        EXEC @result = sys.sp_getapplock @Resource = N'TreeRetrievalPTIT26.Index',
            @LockMode = 'Exclusive', @LockOwner = 'Transaction', @LockTimeout = 10000;
        IF @result < 0 THROW 51000, N'Cannot lock the tree catalog for indexing.', 1;
    """)


def assign_families(cursor, mapping):
    """Assign known folder labels while preserving existing manual assignments."""
    rows = list(cursor.execute("SELECT species_id, name, family_id FROM dbo.species"))
    family_ids = {row[1]: row[0] for row in
                  cursor.execute("SELECT family_id, name FROM dbo.plant_family")}
    updated = 0
    unmapped = []
    for species_id, name, existing_family_id in rows:
        if existing_family_id is not None:
            continue
        family = mapping.get(name)
        if family is None:
            unmapped.append(name)
            continue
        if family not in family_ids:
            family_ids[family] = cursor.execute("""
                INSERT INTO dbo.plant_family (name) OUTPUT INSERTED.family_id VALUES (?)
                """, family).fetchone()[0]
        cursor.execute("UPDATE dbo.species SET family_id = ? WHERE species_id = ?",
                       family_ids[family], species_id)
        updated += 1
    return {"assigned": updated, "unmapped": sorted(unmapped)}


def store_catalog(db, records, pack, version, replace):
    cursor = db.cursor()
    lock_catalog(cursor)
    previous_assignments = {}
    if cursor.execute("SELECT TOP (1) image_id FROM dbo.tree_image").fetchone():
        if not replace:
            raise ValueError("CSDL đã có ảnh. Dùng --replace nếu muốn nạp lại toàn bộ tập ảnh.")
        cursor.execute("DELETE FROM dbo.tree_image")
    if replace:
        previous_assignments = dict((row[0], row[1]) for row in
                                    cursor.execute("SELECT name, family_id FROM dbo.species"))
        cursor.execute("DELETE FROM dbo.species")
    species_ids = {}
    for species, path, digest, png, feature in records:
        if species not in species_ids:
            species_ids[species] = cursor.execute("""
                INSERT INTO dbo.species (name, family_id)
                OUTPUT INSERTED.species_id VALUES (?, ?)
                """, species, previous_assignments.get(species)).fetchone()[0]
        image_id = cursor.execute("""
            INSERT INTO dbo.tree_image (species_id, relative_path, pixel_sha256, png)
            OUTPUT INSERTED.image_id VALUES (?, ?, ?, ?)
            """, species_ids[species], path, digest, png).fetchone()[0]
        cursor.execute("""
            INSERT INTO dbo.image_feature (
                image_id, feature_version, aspect, crown, circularity, lbp,
                glcm, rgb, hsv, green, saturation, brightness, sift_count, sift
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, image_id, version, *map(float, feature.shape), pack(feature.lbp),
            pack(feature.glcm), pack(feature.rgb), pack(feature.hsv),
            feature.green, feature.saturation, feature.brightness,
            len(feature.sift), pack(feature.sift))
