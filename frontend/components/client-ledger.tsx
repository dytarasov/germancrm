"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { LedgerEntry, LedgerKind, Settings } from "@/lib/api-types";
import { fmtDate, fmtMoney, isoToday } from "@/lib/format";
import { Badge, Button, Field, Input, Section, Seg, cx } from "./ui";
import { DatePicker } from "./date-picker";
import { toastError, toastSaved } from "./toasts";

const KIND: Record<LedgerKind, { label: string; cls: string }> = {
  purchase: {
    label: "Закупка",
    cls: "bg-blue-500/12 text-blue-700 dark:text-blue-400",
  },
  delivery: {
    label: "Доставка",
    cls: "bg-violet-500/12 text-violet-700 dark:text-violet-400",
  },
  payment: {
    label: "Оплата",
    cls: "bg-green-500/12 text-green-700 dark:text-green-400",
  },
};

const num = (v: string) => parseFloat(v.replace(",", ".")) || 0;

/** Как строка двигает баланс клиента: оплата +, закупка и доставка −. */
const delta = (e: LedgerEntry) =>
  parseFloat(e.paid_usd) -
  parseFloat(e.purchase_usd) -
  parseFloat(e.income_usd);

function detail(e: LedgerEntry): string {
  if (e.kind === "purchase")
    return parseFloat(e.income_usd) > 0
      ? `${fmtMoney(e.purchase_usd)} + ком. ${fmtMoney(e.income_usd)}`
      : "";
  if (e.kind === "delivery" && e.weight_kg)
    return `${parseFloat(e.weight_kg)} кг`;
  return "";
}

function Balance({ value }: { value: number }) {
  if (Math.abs(value) < 0.005)
    return <span className="text-muted tnum">0</span>;
  return value < 0 ? (
    <span className="font-semibold text-amber-700 tnum dark:text-amber-400">
      долг {fmtMoney(-value)}
    </span>
  ) : (
    <span className="font-semibold text-green-700 tnum dark:text-green-400">
      аванс {fmtMoney(value)}
    </span>
  );
}

type Form = {
  kind: LedgerKind;
  date: string;
  purchase: string;
  income: string;
  paid: string;
  weight: string;
  rate: string;
  comment: string;
};

const EMPTY: Omit<Form, "rate"> = {
  kind: "purchase",
  date: isoToday(),
  purchase: "",
  income: "",
  paid: "",
  weight: "",
  comment: "",
};

function toForm(e: LedgerEntry): Form {
  const w = e.weight_kg ? parseFloat(e.weight_kg) : 0;
  const income = parseFloat(e.income_usd);
  return {
    kind: e.kind,
    date: e.entry_on,
    purchase: e.kind === "purchase" ? String(parseFloat(e.purchase_usd)) : "",
    income: income > 0 ? String(income) : "",
    paid: e.kind === "payment" ? String(parseFloat(e.paid_usd)) : "",
    weight: w ? String(w) : "",
    rate: w ? String(Math.round((income / w) * 100) / 100) : "",
    comment: e.comment ?? "",
  };
}

/** Лента клиента: закупки, доставки и оплаты без привязки к заказам, с остатком после каждой строки. */
export function ClientLedger({
  clientId,
  entries,
}: {
  clientId: number;
  entries: LedgerEntry[];
}) {
  const qc = useQueryClient();
  const { data: settings } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Settings>("/api/settings"),
  });
  const defaultRate = String(settings?.commission_per_kg_usd ?? 50);

  const [f, setF] = useState<Form>({ ...EMPTY, rate: "" });
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const rate = f.rate || defaultRate;
  const set = (patch: Partial<Form>) => setF((cur) => ({ ...cur, ...patch }));

  // доставка: сумма = вес × тариф, пока её не вписали руками
  const deliverySum =
    f.income ||
    (num(f.weight) && num(rate) ? String(num(f.weight) * num(rate)) : "");

  // остаток после каждой строки — считаем от старых к новым, показываем новые сверху
  let running = 0;
  const rows = entries.map((e) => ({ e, after: (running += delta(e)) }));
  const balance = running;
  rows.reverse();

  const reload = () => {
    qc.invalidateQueries({ queryKey: ["client", clientId] });
    qc.invalidateQueries({ queryKey: ["clients"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const body = () => ({
    kind: f.kind,
    entry_on: f.date,
    purchase_usd: f.kind === "purchase" ? num(f.purchase).toFixed(2) : null,
    income_usd:
      f.kind === "purchase"
        ? f.income.trim()
          ? num(f.income).toFixed(2)
          : null
        : f.kind === "delivery"
          ? num(deliverySum).toFixed(2)
          : null,
    paid_usd: f.kind === "payment" ? num(f.paid).toFixed(2) : null,
    weight_kg:
      f.kind === "delivery" && f.weight.trim()
        ? num(f.weight).toFixed(2)
        : null,
    comment: f.comment.trim() || null,
  });

  const canSave =
    (f.kind === "purchase" && num(f.purchase) > 0) ||
    (f.kind === "delivery" && num(deliverySum) > 0) ||
    (f.kind === "payment" && num(f.paid) > 0);

  const reset = () => {
    setF({ ...EMPTY, date: isoToday(), rate: "" });
    setEditing(null);
  };

  const save = () => {
    setBusy(true);
    const req =
      editing === null
        ? api.post(`/api/clients/${clientId}/ledger`, body())
        : api.patch(`/api/ledger/${editing}`, body());
    req
      .then(() => {
        toastSaved(
          undefined,
          editing === null ? "Строка добавлена" : "Строка исправлена",
        );
        reset();
        reload();
      })
      .catch((err) => toastError(err.message))
      .finally(() => setBusy(false));
  };

  const remove = (e: LedgerEntry) => {
    api
      .del(`/api/ledger/${e.id}`)
      .then(() => {
        toastSaved(
          () =>
            api
              .post(`/api/clients/${clientId}/ledger`, {
                kind: e.kind,
                entry_on: e.entry_on,
                purchase_usd: e.purchase_usd,
                income_usd: e.income_usd,
                paid_usd: e.paid_usd,
                weight_kg: e.weight_kg,
                comment: e.comment,
              })
              .then(reload),
          "Строка удалена",
        );
        if (editing === e.id) reset();
        reload();
      })
      .catch((err) => toastError(err.message));
  };

  const money = (
    label: string,
    value: string,
    onChange: (v: string) => void,
    hint?: string,
  ) => (
    <Field label={label}>
      <Input
        className="tnum"
        inputMode="decimal"
        placeholder={hint ?? "0.00"}
        value={value}
        onChange={(ev) => onChange(ev.target.value)}
      />
    </Field>
  );

  return (
    <Section
      title="Лента"
      actions={
        entries.length > 0 && (
          <span className="text-[13px]">
            <span className="text-muted">Остаток: </span>
            <Balance value={balance} />
          </span>
        )
      }
    >
      <div className="space-y-4">
        <div className="space-y-3 rounded-lg border border-line p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Seg
              value={f.kind}
              onChange={(kind) => set({ kind })}
              options={[
                { value: "purchase", label: "Закупка" },
                { value: "delivery", label: "Доставка" },
                { value: "payment", label: "Оплата" },
              ]}
            />
            {editing !== null && (
              <span className="text-[12.5px] text-muted">Исправляю строку</span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="col-span-2 sm:col-span-1">
              <Field label="Дата">
                <DatePicker
                  className="w-full"
                  value={f.date}
                  onChange={(v) => set({ date: v ?? isoToday() })}
                />
              </Field>
            </div>
            {f.kind === "purchase" && (
              <>
                {money("Закупка, $", f.purchase, (purchase) =>
                  set({ purchase }),
                )}
                {money(
                  "Комиссия, $",
                  f.income,
                  (income) => set({ income }),
                  "если есть",
                )}
              </>
            )}
            {f.kind === "delivery" && (
              <>
                {money("Вес, кг", f.weight, (weight) => set({ weight }))}
                {money(
                  "Тариф, $/кг",
                  f.rate,
                  (r) => set({ rate: r }),
                  defaultRate,
                )}
                {money(
                  "Сумма, $",
                  f.income,
                  (income) => set({ income }),
                  deliverySum || "0.00",
                )}
              </>
            )}
            {f.kind === "payment" &&
              money("Сумма, $", f.paid, (paid) => set({ paid }))}
          </div>
          <Field label="Комментарий">
            <Input
              placeholder={
                f.kind === "purchase"
                  ? "Что купили, например «12 пар кроссовок»"
                  : f.kind === "delivery"
                    ? "Что отправили"
                    : "Как пришли деньги"
              }
              value={f.comment}
              onChange={(ev) => set({ comment: ev.target.value })}
            />
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              className="h-10 sm:h-8"
              disabled={!canSave || busy}
              onClick={save}
            >
              {editing === null ? "Добавить" : "Сохранить"}
            </Button>
            {editing !== null && (
              <Button className="h-10 sm:h-8" onClick={reset}>
                Отмена
              </Button>
            )}
          </div>
        </div>

        {rows.length === 0 ? (
          <p className="py-4 text-center text-[13px] text-muted">
            Строк пока нет. Удобно для клиентов, которых ведёте не по заказам, а
            общим остатком.
          </p>
        ) : (
          <ul className="divide-y divide-line/60">
            {rows.map(({ e, after }) => {
              const d = delta(e);
              const extra = detail(e);
              return (
                <li
                  key={e.id}
                  className={cx(
                    "flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-[13.5px]",
                    editing === e.id && "bg-accent-soft/40",
                  )}
                >
                  <span className="w-24 shrink-0 text-muted">
                    {fmtDate(e.entry_on)}
                  </span>
                  <Badge className={KIND[e.kind].cls}>
                    {KIND[e.kind].label}
                  </Badge>
                  <span className="min-w-0 flex-1 basis-40">
                    {e.comment ?? <span className="text-muted">—</span>}
                    {extra && (
                      <span className="ml-2 text-[12.5px] text-muted">
                        {extra}
                      </span>
                    )}
                  </span>
                  <span
                    className={cx(
                      "w-24 text-right font-medium tnum",
                      d > 0 && "text-green-700 dark:text-green-400",
                    )}
                  >
                    {d > 0 ? "+" : "−"}
                    {fmtMoney(Math.abs(d))}
                  </span>
                  <span className="w-32 text-right text-[12.5px]">
                    <Balance value={after} />
                  </span>
                  <span className="flex gap-1">
                    <Button
                      variant="ghost"
                      className="h-8 sm:h-7"
                      onClick={() => {
                        setEditing(e.id);
                        setF(toForm(e));
                      }}
                    >
                      Изменить
                    </Button>
                    <Button
                      variant="ghost"
                      className="h-8 sm:h-7"
                      onClick={() => remove(e)}
                    >
                      Удалить
                    </Button>
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Section>
  );
}
