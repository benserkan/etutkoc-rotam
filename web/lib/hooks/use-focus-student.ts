"use client";

import * as React from "react";

/**
 * Görüşme modu (2026-12-03): koç öğrenciyle yan yana / ekran paylaşarak çalışırken panel o
 * öğrenciye kilitlenir — menü, öğrenci listesi, pano sayıları, tahsilat ve yalnız koça ait
 * uyarılar görünmez. Durum sekmeye özeldir (sessionStorage): sekme kapanınca mod biter.
 */
export interface FocusStudent {
  id: number;
  name: string;
}

const KEY = "rotam:gorusme-modu";
const EVENT = "rotam:gorusme-modu:change";

function read(): string | null {
  try {
    return window.sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

function parse(raw: string | null): FocusStudent | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as FocusStudent;
    return typeof v?.id === "number" && typeof v?.name === "string" ? v : null;
  } catch {
    return null;
  }
}

export function useFocusStudent(): FocusStudent | null {
  const raw = React.useSyncExternalStore(subscribe, read, () => null);
  return React.useMemo(() => parse(raw), [raw]);
}

export function enterFocus(student: FocusStudent) {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(student));
  } catch {
    /* depolama kapalıysa mod açılamaz */
  }
  window.dispatchEvent(new Event(EVENT));
}

export function exitFocus() {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    /* yok say */
  }
  window.dispatchEvent(new Event(EVENT));
}
