-- Лента клиента: деньги без привязки к заказу (опт, партии, доставка по весу).
-- Строка двигает баланс клиента на paid - purchase - income;
-- income — мой доход (комиссия закупки или цена доставки), идёт в прибыль по entry_on.
CREATE TABLE client_ledger (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id    BIGINT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    entry_on     DATE NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('purchase', 'delivery', 'payment')),
    purchase_usd NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (purchase_usd >= 0),
    income_usd   NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (income_usd >= 0),
    paid_usd     NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (paid_usd >= 0),
    weight_kg    NUMERIC(8,2) CHECK (weight_kg > 0),
    comment      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_client_ledger_client ON client_ledger (client_id, entry_on);
CREATE INDEX idx_client_ledger_entry_on ON client_ledger (entry_on);
