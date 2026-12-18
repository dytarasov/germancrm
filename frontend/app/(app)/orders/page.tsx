"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useDebounced } from "@/lib/use-debounced";
import { useUrlState } from "@/lib/use-url-state";
import { api } from "@/lib/api";
import type { ClientListItem, OrderListItem, OrderStatus } from "@/lib/api-types";
import { STATUS_LABEL } from "@/lib/status";
import { fmtMoney } from "@/lib/format";
import { Badge, Button, Card, EmptyState, Input, Seg } from "@/components/ui";
import { SelectBox } from "@/components/select-box";
import { OrderCard, OrderRow, OrdersTableHead } from "@/components/orders-table";
import { NewOrderModal } from "@/components/new-order-modal";

type SegVal = "active" | "closed" | "all";

const ALL_STATUSES: OrderStatus[] = [
  "purchased",
  "shipped",
  "at_warehouse",
  "in_flight",
  "delivered",
  "closed",
  "cancelled",
  "refunded",
];

export default function OrdersPage() {
  const [seg, setSeg] = useUrlState<SegVal>("seg", "active");
  const [status, setStatus] = useUrlState("status", "");
  const [clientId, setClientId] = useUrlState("client", "");
  const [search, setSearch] = useUrlState("q", "");
  const [modal, setModal] = useState(false);

  const debouncedSearch = useDebounced(search.trim());
  const params: Record<string, string | boolean | undefined> = {
    search: debouncedSearch || undefined,
    status: status || undefined,
    client_id: clientId || undefined,
  };
  if (seg === "active") params.active = true;
  if (seg === "closed") params.active = false;

  const { data: orders, isLoading } = useQuery({
    queryKey: ["orders", params],
    queryFn: () => api.get<OrderListItem[]>("/api/orders", params),
    placeholderData: keepPreviousData,
  });
  const { data: clients } = useQuery({
    queryKey: ["clients", ""],
    queryFn: () => api.get<ClientListItem[]>("/api/clients"),
  });

  const groups = useMemo(() => {
    const map = new Map<number, { name: string; orders: OrderListItem[] }>();
    for (const o of orders ?? []) {
      const g = map.get(o.client_id) ?? { name: o.client_name, orders: [] };
      g.orders.push(o);
      map.set(o.client_id, g);
    }
    return [...map.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name, "ru"));
  }, [orders]);

  // Итоги по всем заказам, прошедшим текущие фильтры (список не пагинируется).
  const totals = useMemo(() => {
    const num = (v: string | null) => (v === null ? 0 : parseFloat(v));
    const list = orders ?? [];
    return {
      count: list.length,
      purchase: list.reduce((s, o) => s + num(o.purchase_price_usd), 0),
      commission: list.reduce((s, o) => s + num(o.commission_usd), 0),
      due: list.reduce((s, o) => s + num(o.due_usd), 0),
      noCommission: list.filter((o) => o.commission_usd === null).length,
    };
  }, [orders]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-[17px] font-semibold tracking-tight">Заказы</h1>
        <Button variant="primary" onClick={() => setModal(true)}>
          Новый заказ
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Seg
          value={seg}
          onChange={setSeg}
          options={[
            { value: "active", label: "Активные" },
            { value: "closed", label: "Закрытые" },
            { value: "all", label: "Все" },
          ]}
        />
        <SelectBox
          value={status}
          onChange={setStatus}
          placeholder="Статус"
          options={[
            { value: "", label: "Любой статус" },
            ...ALL_STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s] })),
          ]}
        />
        <SelectBox
          value={clientId}
          onChange={setClientId}
          placeholder="Клиент"
          options={[
            { value: "", label: "Все клиенты" },
            ...(clients ?? []).map((c) => ({ value: String(c.id), label: c.name })),
          ]}
        />
        <Input
          className="w-full sm:max-w-60"
          placeholder="Поиск: имя, номер, трек…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <Card>
        {isLoading ? (
          <p className="py-12 text-center text-[13px] text-muted">Загрузка…</p>
        ) : (orders ?? []).length === 0 ? (
          <EmptyState
            title="Заказов не найдено"
            hint="Создайте первый заказ — кнопка «Новый заказ» справа сверху."
          />
        ) : (
          <>
            {/* Таблица (sm+), при нехватке ширины скроллится внутри карточки */}
            <div className="hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[840px]">
                <OrdersTableHead showClient />
                <tbody>
                  <tr className="border-b border-line bg-surface2/50 text-[13px] font-semibold">
                    <td className="px-3 py-2" colSpan={3}>
                      Итого
                      <span className="ml-2 text-[12px] font-normal text-muted">
                        {totals.count} зак.
                        {totals.noCommission > 0 && ` · ${totals.noCommission} без комиссии`}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right tnum">
                      {fmtMoney(totals.purchase)}
                    </td>
                    <td className="px-3 py-2 text-right tnum">
                      {fmtMoney(totals.commission)}
                    </td>
                    <td />
                    <td className="px-3 py-2 text-right tnum">
                      {fmtMoney(totals.due)}
                    </td>
                  </tr>
                  {groups.map(([cid, g]) => {
                    const debt = g.orders.reduce(
                      (s, o) => s + (o.due_usd !== null ? parseFloat(o.due_usd) : 0),
                      0,
                    );
                    const noCom = g.orders.filter((o) => o.commission_usd === null).length;
                    return [
                      <tr key={`g${cid}`} className="border-b border-line bg-line/60">
                        <td colSpan={7} className="border-l-2 border-l-accent px-3 py-2">
                          <Link
                            href={`/clients/${cid}`}
                            className="text-[14px] font-semibold text-accent hover:underline"
                          >
                            {g.name}
                          </Link>
                          <span className="ml-2 text-[12px] text-muted">
                            {g.orders.length} зак. · остаток {fmtMoney(debt)}
                          </span>
                          {noCom > 0 && (
                            <Badge className="ml-2 bg-amber-500/15 text-amber-700 dark:text-amber-400">
                              +{noCom} без комиссии
                            </Badge>
                          )}
                        </td>
                      </tr>,
                      ...g.orders.map((o) => <OrderRow key={o.id} order={o} showClient />),
                    ];
                  })}
                </tbody>
              </table>
            </div>
            {/* Карточки (<sm), группировка по клиентам сохраняется */}
            <div className="sm:hidden">
              {/* нижнюю границу даёт заголовок первой группы (border-y) */}
              <div className="bg-surface2/50 px-3 py-2 text-[12.5px]">
                <div className="font-semibold">
                  Итого
                  <span className="ml-2 text-[12px] font-normal text-muted">
                    {totals.count} зак.
                    {totals.noCommission > 0 && ` · ${totals.noCommission} без комиссии`}
                  </span>
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[12px] tnum">
                  <span>зак. {fmtMoney(totals.purchase)}</span>
                  <span>ком. {fmtMoney(totals.commission)}</span>
                  <span className="ml-auto font-semibold">ост. {fmtMoney(totals.due)}</span>
                </div>
              </div>
              {groups.map(([cid, g]) => {
                const debt = g.orders.reduce(
                  (s, o) => s + (o.due_usd !== null ? parseFloat(o.due_usd) : 0),
                  0,
                );
                const noCom = g.orders.filter((o) => o.commission_usd === null).length;
                return (
                  <div key={cid}>
                    <div className="border-y border-line border-l-2 border-l-accent bg-line/60 px-3 py-2 first:border-t-0">
                      <Link
                        href={`/clients/${cid}`}
                        className="text-[14px] font-semibold text-accent hover:underline"
                      >
                        {g.name}
                      </Link>
                      <span className="ml-2 text-[12px] text-muted">
                        {g.orders.length} зак. · {fmtMoney(debt)}
                      </span>
                      {noCom > 0 && (
                        <Badge className="ml-2 bg-amber-500/15 text-amber-700 dark:text-amber-400">
                          +{noCom} без комиссии
                        </Badge>
                      )}
                    </div>
                    <ul className="divide-y divide-line/60">
                      {g.orders.map((o) => (
                        <OrderCard key={o.id} order={o} />
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </Card>

      <NewOrderModal open={modal} onClose={() => setModal(false)} />
    </div>
  );
}
