USE [TreeRetrievalPTIT26];
GO
SELECT
    (SELECT COUNT(*) FROM dbo.species) AS species_count,
    (SELECT COUNT(*) FROM dbo.tree_image) AS image_count,
    (SELECT COUNT(*) FROM dbo.image_feature WHERE feature_version = 1) AS feature_count_v1,
    (SELECT COUNT(*) FROM dbo.tree_image AS i
     WHERE NOT EXISTS (
         SELECT 1 FROM dbo.image_feature AS f
         WHERE f.image_id = i.image_id AND f.feature_version = 1
     )) AS images_missing_features_v1;

SELECT s.name AS species_name, COUNT(i.image_id) AS image_count
FROM dbo.species AS s
LEFT JOIN dbo.tree_image AS i ON i.species_id = s.species_id
GROUP BY s.name
ORDER BY s.name;

SELECT p.name AS plant_family, COUNT(DISTINCT s.species_id) AS species_count,
       COUNT(i.image_id) AS image_count
FROM dbo.species AS s
LEFT JOIN dbo.plant_family AS p ON p.family_id = s.family_id
LEFT JOIN dbo.tree_image AS i ON i.species_id = s.species_id
GROUP BY p.name
ORDER BY p.name;

DBCC CHECKCONSTRAINTS WITH ALL_CONSTRAINTS;
GO
