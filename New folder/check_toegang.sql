DELIMITER $$

CREATE PROCEDURE CheckToegang(
    IN p_kenteken VARCHAR(15)
)
BEGIN
    IF EXISTS (
        SELECT 1
        FROM medewerkers
        WHERE kenteken = p_kenteken
    ) THEN

        INSERT INTO toegang_log (kenteken, status, type)
        VALUES (p_kenteken, 'TOEGANG TOEGESTAAN', 'MEDEWERKER');

        SELECT
            'TOEGANG TOEGESTAAN' AS status,
            'MEDEWERKER' AS type;

    ELSEIF EXISTS (
        SELECT 1
        FROM bezoekers b
        INNER JOIN verblijven v
            ON b.bezoeker_id = v.bezoeker_id
        WHERE b.kenteken = p_kenteken
        AND CURDATE() BETWEEN v.aankomstdatum AND v.vertrekdatum
    ) THEN

        INSERT INTO toegang_log (kenteken, status, type)
        VALUES (p_kenteken, 'TOEGANG TOEGESTAAN', 'BEZOEKER');

        SELECT
            'TOEGANG TOEGESTAAN' AS status,
            'BEZOEKER' AS type;

    ELSE

        INSERT INTO toegang_log (kenteken, status, type)
        VALUES (p_kenteken, 'TOEGANG GEWEIGERD', 'ONBEKEND');

        SELECT
            'TOEGANG GEWEIGERD' AS status,
            'ONBEKEND' AS type;

    END IF;

END$$

DELIMITER ;