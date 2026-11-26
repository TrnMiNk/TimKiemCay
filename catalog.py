"""SQL Server indexing, exact retrieval and deterministic held-out evaluation."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from dataclasses import dataclass
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from features import Feature, VERSION, encode_png, extract, fingerprint, prepare, scores
from sqlserver import assign_families, connect, fetch_png, lock_catalog, store_catalog

ROOT = Path(__file__).resolve().parent


@dataclass
class Entry:
    image_id: int
    path: str
    species: str
    digest: str
    feature: Feature
    family: str | None = None


def pack(array):
    return np.asarray(array, dtype="<f4").tobytes()


def unpack(data):
    return np.frombuffer(data, dtype="<f4").astype(np.float64)


def collect_records(dataset):
    if not dataset.is_dir():
        raise ValueError(f"Không tìm thấy thư mục dữ liệu: {dataset}")
    paths = sorted(p for p in dataset.rglob("*")
                   if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not paths:
        raise ValueError("Không tìm thấy ảnh PNG/JPEG trong thư mục dữ liệu.")
    groups = defaultdict(list)
    records = []
    rejected = []
    for path in paths:
        relative = path.relative_to(dataset)
        if len(relative.parts) < 2:
            rejected.append([relative.as_posix(), "Thiếu thư mục tên loài"])
            continue
        species = relative.parts[0]
        if len(species.encode("utf-16-le")) > 510 or len(relative.as_posix().encode("utf-16-le")) > 800:
            rejected.append([relative.as_posix(), "Tên loài hoặc đường dẫn vượt giới hạn cột SQL Server"])
            continue
        try:
            canvas = prepare(path.read_bytes())
            digest = fingerprint(canvas)
        except (ValueError, OSError, cv2.error) as error:
            rejected.append([relative.as_posix(), str(error)])
            continue
        groups[digest].append((species, relative.as_posix(), canvas))
    for digest, group in groups.items():
        if len({species for species, _, _ in group}) > 1:
            rejected.extend([path, "Ảnh trùng có nhãn loài mâu thuẫn"]
                            for _, path, _ in group)
            continue
        species, path, canvas = group[0]
        rejected.extend([duplicate, f"Trùng ảnh {path}"] for _, duplicate, _ in group[1:])
        records.append((species, path, digest, encode_png(canvas), extract(canvas)))
    if not records:
        raise ValueError("Không có ảnh đạt điều kiện. CSDL hiện có được giữ nguyên.")

    return records, {"files": len(paths), "indexed": len(records),
                     "species": len({r[0] for r in records}), "rejected": rejected}


def family_mapping():
    with (ROOT / "families.csv").open(encoding="utf-8-sig", newline="") as file:
        return {row["species"].strip(): row["family"].strip()
                for row in csv.DictReader(file) if row["species"].strip() and row["family"].strip()}


def update_families():
    mapping = family_mapping()
    with closing(connect()) as db:
        try:
            cursor = db.cursor()
            lock_catalog(cursor)
            result = assign_families(cursor, mapping)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return result


def index_dataset(dataset, replace=False):
    records, summary = collect_records(dataset)
    mapping = family_mapping()
    with closing(connect()) as db:
        try:
            store_catalog(db, records, pack, VERSION, replace)
            summary["families"] = assign_families(db.cursor(), mapping)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return summary


def load_entries(db):
    rows = db.execute("""
        SELECT i.image_id, i.relative_path, s.name, i.pixel_sha256,
               f.aspect, f.crown, f.circularity, f.lbp, f.glcm, f.rgb, f.hsv,
               f.green, f.saturation, f.brightness, f.sift_count, f.sift, p.name
        FROM dbo.tree_image AS i JOIN dbo.species AS s ON s.species_id = i.species_id
        JOIN dbo.image_feature AS f ON f.image_id = i.image_id
        LEFT JOIN dbo.plant_family AS p ON p.family_id = s.family_id
        WHERE f.feature_version = ?
        """, VERSION)
    entries = []
    for image_id, path, species, digest, ar, crown, c, lbp, glcm, rgb, hsv, green, s, v, n, sift, family in rows:
        f = Feature(np.array([ar, crown, c]), unpack(lbp), unpack(glcm), unpack(rgb),
                    unpack(hsv), green, s, v, np.frombuffer(sift, dtype="<f4").reshape(n, 128))
        entries.append(Entry(image_id, path, species, digest, f, family))
    return sorted(entries, key=lambda entry: entry.path)


def top_hits(feature, gallery, digest=None, limit=5):
    candidates = []
    for entry in gallery:
        if entry.digest != digest:
            parts = scores(feature, entry.feature)
            candidates.append({"id": entry.image_id, "path": entry.path, "species": entry.species,
                               "family": entry.family, **parts})
    candidates.sort(key=lambda row: (-row["score"], row["path"]))
    return candidates[:limit]


def rank_families(hits):
    """Use the two closest images per species, then its best score per family."""
    by_species = defaultdict(list)
    for hit in hits:
        if hit["family"]:
            by_species[hit["species"]].append(hit)
    by_family = {}
    for neighbors in by_species.values():
        best = neighbors[0]
        score = best["score"]
        if len(neighbors) >= 2:
            score = 0.75 * score + 0.25 * neighbors[1]["score"]
        family = best["family"]
        by_family[family] = max(by_family.get(family, 0.0), score)
    return sorted(by_family.items(), key=lambda item: (-item[1], item[0]))


def split_entries(entries):
    counts = Counter(entry.species for entry in entries)
    seen = set()
    queries, gallery = [], []
    for entry in entries:
        if counts[entry.species] >= 2 and entry.species not in seen:
            queries.append(entry)
            seen.add(entry.species)
        else:
            gallery.append(entry)
    return queries, gallery


def evaluate(output):
    output.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db:
        entries = load_entries(db)
        queries, gallery = split_entries(entries)
        counts = Counter(entry.species for entry in entries)
        if not queries or len(gallery) < 5:
            raise ValueError("Cần ảnh truy vấn có loài lặp và ít nhất 5 ảnh trong tập tra cứu.")
        gallery_counts = Counter(entry.species for entry in gallery)
        result_rows = []
        detail = None
        for query in queries:
            raw = fetch_png(db, query.image_id)
            if raw is None:
                raise ValueError("Danh mục đã thay đổi. Dừng tác vụ lập chỉ mục rồi chạy lại đánh giá.")
            before = perf_counter()
            canvas = prepare(raw)
            feature = extract(canvas)
            hits = top_hits(feature, gallery, fingerprint(canvas))
            elapsed = (perf_counter() - before) * 1000
            flags = [hit["species"] == query.species for hit in hits]
            relevant = gallery_counts[query.species]
            correct = sum(flags)
            result_rows.append({"query": query.path, "species": query.species, "relevant": relevant,
                                "correct_top5": correct, "hit1": int(flags[0]), "hit5": int(any(flags)),
                                "precision5": correct / 5, "recall5": correct / relevant,
                                "ap5": sum(sum(flags[:i]) / i for i, yes in enumerate(flags, 1) if yes)
                                       / min(relevant, 5), "ms": elapsed})
            if detail is None:
                (output / "query.png").write_bytes(raw)
                for rank, hit in enumerate(hits, 1):
                    png = fetch_png(db, hit["id"])
                    if png is None:
                        raise ValueError("Danh mục đã thay đổi trong lúc đánh giá.")
                    (output / f"rank_{rank}.png").write_bytes(png)
                detail = {"query": query.path, "features": feature.values(), "hits": hits}
        with (output / "queries.csv").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=list(result_rows[0]))
            writer.writeheader()
            writer.writerows(result_rows)
        fields = ("hit1", "hit5", "precision5", "recall5", "ap5", "ms")
        summary = {k: sum(r[k] for r in result_rows) / len(result_rows) for k in fields}
        summary.update({"queries": len(queries), "gallery": len(gallery),
                        "indexed": len(entries), "species": len(counts),
                        "database_engine": "Microsoft SQL Server"})
        (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        (output / "example.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("index")
    build.add_argument("dataset", type=Path)
    build.add_argument("--replace", action="store_true")
    sub.add_parser("assign-families", help="Gắn họ cây cho dữ liệu đã nạp theo families.csv")
    test = sub.add_parser("evaluate")
    test.add_argument("--output", type=Path, default=ROOT / "results_sqlserver")
    args = parser.parse_args()
    if args.command == "index":
        result = index_dataset(args.dataset, args.replace)
    elif args.command == "assign-families":
        result = update_families()
    else:
        result = evaluate(args.output)
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
