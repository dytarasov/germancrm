"use client";

import { useCallback, useEffect, useState } from "react";

/**
 * Состояние в адресе страницы (?key=value): после перехода в заказ «назад» возвращает фильтр.
 * window вместо useSearchParams — без Suspense-обёртки для статических страниц;
 * значение по умолчанию в адрес не пишется.
 */
export function useUrlState<T extends string = string>(
  key: string,
  initial: NoInfer<T>,
): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(initial);

  useEffect(() => {
    const v = new URLSearchParams(window.location.search).get(key);
    if (v !== null) setValue(v as T);
  }, [key]);

  const set = useCallback(
    (v: T) => {
      setValue(v);
      const url = new URL(window.location.href);
      if (v === initial) url.searchParams.delete(key);
      else url.searchParams.set(key, v);
      window.history.replaceState(null, "", url);
    },
    [key, initial],
  );

  return [value, set];
}
