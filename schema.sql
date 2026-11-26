-- Chạy toàn bộ tệp trong SQL Server Management Studio (SSMS).
USE [master];
GO
IF DB_ID(N'TreeRetrievalPTIT26') IS NULL
    EXEC(N'CREATE DATABASE [TreeRetrievalPTIT26];');
GO
USE [TreeRetrievalPTIT26];
GO

SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.plant_family', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.plant_family (
        family_id INT IDENTITY(1,1) CONSTRAINT PK_plant_family PRIMARY KEY,
        name NVARCHAR(100) NOT NULL CONSTRAINT UQ_plant_family_name UNIQUE
    );
END;

IF OBJECT_ID(N'dbo.species', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.species (
        species_id INT IDENTITY(1,1) CONSTRAINT PK_species PRIMARY KEY,
        name NVARCHAR(255) COLLATE Latin1_General_100_BIN2 NOT NULL
            CONSTRAINT UQ_species_name UNIQUE
    );
END;

IF COL_LENGTH(N'dbo.species', N'family_id') IS NULL
    ALTER TABLE dbo.species ADD family_id INT NULL
        CONSTRAINT FK_species_plant_family REFERENCES dbo.plant_family (family_id);

IF OBJECT_ID(N'dbo.tree_image', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.tree_image (
        image_id BIGINT IDENTITY(1,1) CONSTRAINT PK_tree_image PRIMARY KEY,
        species_id INT NOT NULL CONSTRAINT FK_tree_image_species REFERENCES dbo.species (species_id),
        relative_path NVARCHAR(400) COLLATE Latin1_General_100_BIN2 NOT NULL
            CONSTRAINT UQ_tree_image_path UNIQUE,
        pixel_sha256 CHAR(64) COLLATE Latin1_General_100_BIN2 NOT NULL
            CONSTRAINT UQ_tree_image_sha256 UNIQUE,
        png VARBINARY(MAX) NOT NULL,
        CONSTRAINT CK_tree_image_sha256 CHECK (LEN(pixel_sha256) = 64 AND pixel_sha256 NOT LIKE '%[^0-9a-f]%'),
        CONSTRAINT CK_tree_image_png CHECK (DATALENGTH(png) > 0)
    );
    CREATE INDEX IX_tree_image_species_id ON dbo.tree_image (species_id);
END;

IF OBJECT_ID(N'dbo.image_feature', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.image_feature (
        image_id BIGINT NOT NULL,
        feature_version INT NOT NULL CONSTRAINT CK_feature_version CHECK (feature_version > 0),
        aspect FLOAT(53) NOT NULL CONSTRAINT CK_feature_aspect CHECK (aspect > 0),
        crown FLOAT(53) NOT NULL CONSTRAINT CK_feature_crown CHECK (crown > 0),
        circularity FLOAT(53) NOT NULL CONSTRAINT CK_feature_circularity CHECK (circularity BETWEEN 0 AND 1),
        lbp VARBINARY(1024) NOT NULL CONSTRAINT CK_feature_lbp CHECK (DATALENGTH(lbp) = 1024),
        glcm VARBINARY(16) NOT NULL CONSTRAINT CK_feature_glcm CHECK (DATALENGTH(glcm) = 16),
        rgb VARBINARY(12) NOT NULL CONSTRAINT CK_feature_rgb CHECK (DATALENGTH(rgb) = 12),
        hsv VARBINARY(2048) NOT NULL CONSTRAINT CK_feature_hsv CHECK (DATALENGTH(hsv) = 2048),
        green FLOAT(53) NOT NULL CONSTRAINT CK_feature_green CHECK (green BETWEEN 0 AND 1),
        saturation FLOAT(53) NOT NULL CONSTRAINT CK_feature_saturation CHECK (saturation BETWEEN 0 AND 1),
        brightness FLOAT(53) NOT NULL CONSTRAINT CK_feature_brightness CHECK (brightness BETWEEN 0 AND 1),
        sift_count SMALLINT NOT NULL CONSTRAINT CK_feature_sift_count CHECK (sift_count BETWEEN 0 AND 120),
        sift VARBINARY(MAX) NOT NULL,
        CONSTRAINT PK_image_feature PRIMARY KEY (image_id, feature_version),
        CONSTRAINT FK_feature_tree_image FOREIGN KEY (image_id)
            REFERENCES dbo.tree_image (image_id) ON DELETE CASCADE,
        CONSTRAINT CK_feature_sift_size CHECK (DATALENGTH(sift) = CONVERT(INT, sift_count) * 512)
    );
END;

COMMIT TRANSACTION;
GO
