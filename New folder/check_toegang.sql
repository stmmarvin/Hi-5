CREATE PROCEDURE CheckToegang(
    IN p_kenteken VARCHAR(15)
)
BEGIN

    -- Employee?
    IF EXISTS (
        SELECT 1
        FROM medewerkers
        WHERE kenteken = p_kenteken
    ) THEN

        SELECT
            'TOEGANG TOEGESTAAN' AS status,
            'MEDEWERKER' AS type;

    -- Visitor?
    ELSEIF EXISTS (
        SELECT 1
        FROM bezoekers b
        INNER JOIN verblijven v
            ON b.bezoeker_id = v.bezoeker_id
        WHERE b.kenteken = p_kenteken
        AND CURDATE()
            BETWEEN v.aankomstdatum
            AND v.vertrekdatum
    ) THEN

        SELECT
            'TOEGANG TOEGESTAAN' AS status,
            'BEZOEKER' AS type;

    ELSE

        SELECT
            'TOEGANG GEWEIGERD' AS status,
            'ONBEKEND' AS type;

    END IF;
DELIMITER ;