"use client";

import Link from "next/link";
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Flight, OrderListItem, OrderStatus } from "@/lib/api-types";
import { fmtDate, plural } from "@/lib/format";
import { useUrlState } from "@/lib/use-url-state";
import { Button, Card, EmptyState, Input, Seg } from "@/components/ui";
import { SelectBox } from "@/components/select-box";
import { DELIVERY_LABEL, OrderFlags, StatusBadge } from "@/components/status-badge";
import { pushToast, toastError } from "@/components/toasts";

type Scope = "all" | "arrived";
// «Приехало»: уже на складе в США и дальше — то, что лежит в чемоданах
const ARRIVED: OrderStatus[] = ["at_warehouse", "in_flight", "delivered"];

const kg = (v: string | null) => (v === null ? 0 : parseFloat(v));

type Group = { id: number; name: string; orders: OrderListItem[]; weight: number };

/** Текст для Telegram: клиент — его заказы списком. */
function toText(groups: Group[], title: string): string {
  const lines = [title, ""];
  for (const g of groups) {
    lines.push(`${g.name} (${g.orders.length})`);
    for (const o of g.orders) {
      const bits = [o.store];
      if (o.weight_kg) bits.push(`${kg(o.weight_kg)} кг`);
      if (o.delivery_method) bits.push(DELIVERY_LABEL[o.delivery_method].toLowerCase());
      if (o.is_urgent) bits.push("СРОЧНО");
      lines.push(`• ${o.items} — ${bits.join(", ")}`);
    }
    lines.push("");
  }
  return lines.join("\n").trim();
}

/** Разбор чемоданов: незакрытые заказы, сгруппированные по клиентам. */
export default function UnpackPage() {
  const [scope, setScope] = useUrlState<Scope>("scope", "arrived");
  const [flight, setFlight] = useUrlState("flight", "");
  const [search, setSearch] = useUrlState("q", "");

  const { data: orders, isLoading } = useQuery({
    queryKey: ["orders", { active: true }],
    queryFn: () => api.get<OrderListItem[]>("/api/orders", { active: true }),
  });
  const { data: flights } = useQuery({
    queryKey: ["flights"],
    queryFn: () => api.get<Flight[]>("/api/flights"),
  });

  const groups = useMemo(() => {
    const q = search.trim().toLowerCase();
    const map = new Map<number, Group>();
    for (const o of orders ?? []) {
      if (scope === "arrived" && !ARRIVED.includes(o.status)) continue;
      if (flight === "none" ? o.flight_id !== null : flight && String(o.flight_id) !== flight)
        continue;
      if (q && !`${o.client_name} ${o.items} ${o.store}`.toLowerCase().includes(q)) continue;
      const g = map.get(o.client_id) ?? {
        id: o.client_id,
        name: o.client_name,
        orders: [],
        weight: 0,
      };
      g.orders.push(o);
      g.weight += kg(o.weight_kg);
      map.set(o.client_id, g);
    }
    for (const g of map.values())
      g.orders.sort((a, b) => Number(b.is_urgent) - Number(a.is_urgent) || a.id - b.id);
    return [...map.values()].sort((a, b) => a.name.localeCompare(b.name, "ru"));
  }, [orders, scope, flight, search]);

  const flightLabel = (f: Flight) =>
    `${fmtDate(f.departed_on)}${f.description ? ` · ${f.description}` : ""}`;
  const selectedFlight = (flights ?? []).find((f) => String(f.id) === flight);
  const total = groups.reduce((s, g) => s + g.orders.length, 0);

  const copy = () => {
    const title = selectedFlight
      ? `Разбор рейса ${flightLabel(selectedFlight)}`
      : `Разбор: ${scope === "arrived" ? "приехавшие заказы" : "все заказы в работе"}`;
    navigator.clipboard
      .writeText(toText(groups, title))
      .then(() => pushToast({ title: "Скопировано — вставьте в Telegram", kind: "ok" }))
      .catch(() => toastError("Не удалось скопировать"));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-[17px] font-semibold tracking-tight">Разбор по клиентам</h1>
        <Button variant="primary" disabled={total === 0} onClick={copy}>
          Скопировать для Telegram
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Seg
          value={scope}
          onChange={setScope}
          options={[
            { value: "arrived", label: "Приехало" },
            { value: "all", label: "Все в работе" },
          ]}
        />
        <SelectBox
          className="w-full sm:w-64"
          value={flight}
          onChange={setFlight}
          options={[
            { value: "", label: "Все рейсы" },
            { value: "none", label: "Без рейса" },
            ...(flights ?? []).map((f) => ({ value: String(f.id), label: flightLabel(f) })),
          ]}
        />
        <Input
          className="w-full sm:ml-auto sm:max-w-64"
          placeholder="Клиент, товар, магазин…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {isLoading ? (
        <p className="py-16 text-center text-[13px] text-muted">Загрузка…</p>
      ) : groups.length === 0 ? (
        <Card>
          <EmptyState
            title="Нечего разбирать"
            hint={
              scope === "arrived"
                ? "«Приехало» — заказы со статусом «Получено в США», «Рейс» или «Доставлен». Переключитесь на «Все в работе», чтобы увидеть остальные."
                : "Поменяйте фильтры."
            }
          />
        </Card>
      ) : (
        <>
          <p className="text-[12.5px] text-muted">
            {groups.length} {plural(groups.length, "клиент", "клиента", "клиентов")} · {total}{" "}
            {plural(total, "заказ", "заказа", "заказов")}
          </p>
          <div className="grid grid-cols-1 items-start gap-3 md:grid-cols-2 xl:grid-cols-3">
            {groups.map((g) => (
              <Card key={g.id} className="overflow-hidden">
                <div className="flex items-baseline justify-between gap-2 border-b border-line px-3.5 py-2.5">
                  <Link
                    href={`/clients/${g.id}`}
                    className="min-w-0 truncate text-[14.5px] font-semibold hover:text-accent"
                  >
                    {g.name}
                  </Link>
                  <span className="shrink-0 text-[12.5px] text-muted tnum">
                    {g.orders.length} шт.
                    {g.weight > 0 && ` · ${Math.round(g.weight * 100) / 100} кг`}
                  </span>
                </div>
                <ul className="divide-y divide-line/60">
                  {g.orders.map((o) => (
                    <li key={o.id}>
                      <Link
                        href={`/orders/${o.id}`}
                        className="block px-3.5 py-2 hover:bg-surface2/50"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="min-w-0 truncate text-[13.5px] font-medium">
                            {o.items}
                          </span>
                          <OrderFlags order={o} />
                        </div>
                        <div className="mt-0.5 flex items-center gap-2 text-[12.5px] text-muted">
                          <span className="min-w-0 truncate">
                            {o.store}
                            {o.weight_kg && ` · ${kg(o.weight_kg)} кг`}
                          </span>
                          <span className="ml-auto shrink-0">
                            <StatusBadge status={o.status} />
                          </span>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
