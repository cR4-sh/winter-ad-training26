CREATE DATABASE IF NOT EXISTS skudik CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE skudik;

CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    login VARCHAR(64) NOT NULL UNIQUE,
    password_hash CHAR(64) NOT NULL,
    display_name VARCHAR(255) NOT NULL,
    active TINYINT(1) NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_options (
    option_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    subject VARCHAR(255) NOT NULL,
    locale VARCHAR(12) NOT NULL DEFAULT 'en-US',
    UNIQUE KEY uq_subject (subject),
    CONSTRAINT fk_options_user FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS field_units (
    unit_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id BIGINT UNSIGNED NULL DEFAULT NULL,
    label VARCHAR(96) NOT NULL,
    unit_type ENUM('camera', 'door', 'reader', 'barrier') NOT NULL,
    address VARCHAR(512) NOT NULL,
    zone_name VARCHAR(96) NOT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 0,
    state VARCHAR(32) NOT NULL DEFAULT 'idle',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS configuration_documents (
    document_id TINYINT UNSIGNED PRIMARY KEY,
    namespace VARCHAR(48) NOT NULL UNIQUE,
    payload JSON NOT NULL,
    revision BIGINT UNSIGNED NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS students (
    student_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    full_name VARCHAR(120) NOT NULL,
    cohort VARCHAR(48) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    phone VARCHAR(40) NOT NULL DEFAULT '',
    avatar MEDIUMBLOB NULL,
    avatar_mime VARCHAR(40) NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

INSERT INTO field_units (unit_id, label, unit_type, address, zone_name, enabled, state) VALUES
    (1, 'Class A', 'camera', 'http://127.0.0.1:8081/simulator/frame/1', '', 1, 'online'),
    (2, 'Class B', 'camera', 'http://127.0.0.1:8081/simulator/frame/2', '', 1, 'online'),
    (3, 'Dining room', 'camera', 'http://127.0.0.1:8081/simulator/frame/3', '', 1, 'online'),
    (4, 'Server room door', 'door', 'bus://door/D-14', 'Technical area', 1, 'locked'),
    (5, 'Parking', 'reader', 'bus://parking/R-07', 'parking', 1, 'ready')
ON DUPLICATE KEY UPDATE label = VALUES(label), address = VALUES(address);

INSERT INTO students (student_id, full_name, cohort, email, phone) VALUES
    (1, 'Olivia Bennett', 'Class A-1', 'olivia.bennett@backrooms.university', '+1 555 0101'),
    (2, 'Ethan Carter', 'Class A-1', 'ethan.carter@backrooms.university', '+1 555 0102'),
    (3, 'Mia Collins', 'Class A-1', 'mia.collins@backrooms.university', '+1 555 0103'),
    (4, 'Noah Dawson', 'Class A-1', 'noah.dawson@backrooms.university', '+1 555 0104'),
    (5, 'Ava Edwards', 'Class A-1', 'ava.edwards@backrooms.university', '+1 555 0105'),
    (6, 'Liam Foster', 'Class A-1', 'liam.foster@backrooms.university', '+1 555 0106'),
    (7, 'Sophia Green', 'Class A-2', 'sophia.green@backrooms.university', '+1 555 0107'),
    (8, 'Lucas Harris', 'Class A-2', 'lucas.harris@backrooms.university', '+1 555 0108'),
    (9, 'Isabella Hughes', 'Class A-2', 'isabella.hughes@backrooms.university', '+1 555 0109'),
    (10, 'Mason Jenkins', 'Class A-2', 'mason.jenkins@backrooms.university', '+1 555 0110'),
    (11, 'Amelia Kelly', 'Class A-2', 'amelia.kelly@backrooms.university', '+1 555 0111'),
    (12, 'James Lawson', 'Class A-2', 'james.lawson@backrooms.university', '+1 555 0112'),
    (13, 'Harper Mitchell', 'Class B-1', 'harper.mitchell@backrooms.university', '+1 555 0113'),
    (14, 'Benjamin Nelson', 'Class B-1', 'benjamin.nelson@backrooms.university', '+1 555 0114'),
    (15, 'Evelyn Owens', 'Class B-1', 'evelyn.owens@backrooms.university', '+1 555 0115'),
    (16, 'Elijah Parker', 'Class B-1', 'elijah.parker@backrooms.university', '+1 555 0116'),
    (17, 'Charlotte Reed', 'Class B-1', 'charlotte.reed@backrooms.university', '+1 555 0117'),
    (18, 'Henry Sanders', 'Class B-1', 'henry.sanders@backrooms.university', '+1 555 0118'),
    (19, 'Luna Turner', 'Class B-2', 'luna.turner@backrooms.university', '+1 555 0119'),
    (20, 'Alexander Walker', 'Class B-2', 'alexander.walker@backrooms.university', '+1 555 0120'),
    (21, 'Sofia Young', 'Class B-2', 'sofia.young@backrooms.university', '+1 555 0121'),
    (22, 'Daniel Adams', 'Class B-2', 'daniel.adams@backrooms.university', '+1 555 0122'),
    (23, 'Camila Brooks', 'Class B-2', 'camila.brooks@backrooms.university', '+1 555 0123'),
    (24, 'Matthew Cooper', 'Class B-2', 'matthew.cooper@backrooms.university', '+1 555 0124'),
    (25, 'Aria Diaz', 'Class C-1', 'aria.diaz@backrooms.university', '+1 555 0125'),
    (26, 'Jackson Evans', 'Class C-1', 'jackson.evans@backrooms.university', '+1 555 0126'),
    (27, 'Scarlett Fisher', 'Class C-1', 'scarlett.fisher@backrooms.university', '+1 555 0127'),
    (28, 'Sebastian Griffin', 'Class C-1', 'sebastian.griffin@backrooms.university', '+1 555 0128'),
    (29, 'Victoria Howard', 'Class C-1', 'victoria.howard@backrooms.university', '+1 555 0129'),
    (30, 'Jack Irving', 'Class C-1', 'jack.irving@backrooms.university', '+1 555 0130'),
    (31, 'Secret Bob', '[DELETED] ', 'secret.bob@backrooms.university', '+1 555 0131')
ON DUPLICATE KEY UPDATE full_name = VALUES(full_name), cohort = VALUES(cohort),
    email = VALUES(email), phone = VALUES(phone);

INSERT INTO configuration_documents (document_id, namespace, payload, revision)
VALUES (1, 'recording', JSON_OBJECT(
    'videoPreRecordTime', '8',
    'videoRecordTime', '10',
    'videoFrameRate', '2',
    'videoStorageDir', '/var/lib/skudik/archive'
), 1)
ON DUPLICATE KEY UPDATE document_id = document_id;
