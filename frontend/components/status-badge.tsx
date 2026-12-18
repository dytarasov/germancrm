import type { DeliveryMethod, OrderStatus } from "@/lib/api-types";
import { STATUS_CHIP, STATUS_LABEL } from "@/lib/status";
import { Badge } from "./ui";

export function StatusBadge({ status }: { status: OrderStatus }) {
  return <Badge className={STATUS_CHIP[status]}>{STATUS_LABEL[status]}</Badge>;
}

export function OverdueBadge() {
  return <Badge className="bg-red-500/12 text-red-700 dark:text-red-400">Опаздывает</Badge>;
}

export function NoCommissionBadge() {
  return <Badge className="bg-amber-500/15 text-amber-700 dark:text-amber-400">нет комиссии</Badge>;
}

export function UrgentBadge() {
  return <Badge className="bg-red-500 text-white">Срочно</Badge>;
}

export const DELIVERY_LABEL: Record<DeliveryMethod, string> = {
  ship: "Отправка",
  pickup: "Самовывоз",
};

export function DeliveryBadge({ method }: { method: DeliveryMethod | null }) {
  if (!method) return null;
  return (
    <Badge
      className={
        method === "ship"
          ? "bg-sky-500/12 text-sky-700 dark:text-sky-400"
          : "bg-orange-500/12 text-orange-700 dark:text-orange-400"
      }
    >
      {DELIVERY_LABEL[method]}
    </Badge>
  );
}

/** Срочно + способ получения — рядом с названием заказа в списках. */
export function OrderFlags({
  order,
}: {
  order: { is_urgent: boolean; delivery_method: DeliveryMethod | null };
}) {
  return (
    <>
      {order.is_urgent && <UrgentBadge />}
      <DeliveryBadge method={order.delivery_method} />
    </>
  );
}
