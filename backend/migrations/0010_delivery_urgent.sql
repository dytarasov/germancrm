-- Способ получения (NULL — не выбран) и пометка «срочно».
ALTER TABLE orders
    ADD COLUMN delivery_method TEXT CHECK (delivery_method IN ('ship', 'pickup')),
    ADD COLUMN is_urgent BOOLEAN NOT NULL DEFAULT FALSE;
