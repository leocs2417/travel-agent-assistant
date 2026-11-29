"use client";

import { useEffect, useRef, useState } from "react";
import type { MapProps } from "./workspace";

type Position = [number, number];
interface Overlay {
  on(event: "click", callback: () => void): void;
}
interface MapInstance {
  add(overlays: Overlay[]): void;
  clearMap(): void;
  destroy(): void;
  setFitView(
    overlays: Overlay[],
    immediate: boolean,
    padding: number[],
    maxZoom: number,
  ): void;
  on(event: "complete" | "error", callback: () => void): void;
}
interface SDK {
  Map: new (element: HTMLElement, options: object) => MapInstance;
  Marker: new (options: {
    position: Position;
    content: HTMLElement;
  }) => Overlay;
  Polyline: new (options: object) => Overlay;
}
const browser = () =>
  window as Window & {
    AMap?: SDK;
    _AMapSecurityConfig?: { serviceHost: string };
  };
let loading: Promise<SDK> | undefined;

function loadMap() {
  const key = process.env.NEXT_PUBLIC_AMAP_JS_API_KEY;
  if (!key) return Promise.reject(new Error("Map configuration missing"));
  loading ??= new Promise<SDK>((resolve, reject) => {
    browser()._AMapSecurityConfig = {
      serviceHost: location.origin + "/api/v1/_AMapService",
    };
    const script = document.createElement("script");
    script.src =
      "https://webapi.amap.com/maps?" + new URLSearchParams({ v: "2.0", key });
    script.async = true;
    function fail() {
      clearTimeout(timeout);
      script.remove();
      reject(new Error("Map SDK unavailable"));
    }
    const timeout = window.setTimeout(fail, 12000);
    script.onerror = fail;
    script.onload = () => {
      const sdk = browser().AMap;
      if (!sdk) {
        fail();
        return;
      }
      clearTimeout(timeout);
      resolve(sdk);
    };
    document.head.append(script);
  }).catch((error: unknown) => {
    loading = undefined;
    throw error;
  });
  return loading;
}

export function AmapView({ day, selected, onSelect }: MapProps) {
  const host = useRef<HTMLDivElement>(null);
  const select = useRef(onSelect);
  const [ready, setReady] = useState<{ map: MapInstance; sdk: SDK } | null>(
    null,
  );
  const [failed, setFailed] = useState(false);
  const markerElements = useRef(new Map<string, HTMLButtonElement>());
  useEffect(() => {
    select.current = onSelect;
  }, [onSelect]);
  useEffect(() => {
    let active = true;
    let map: MapInstance | undefined;
    let timeout: number | undefined;
    const unavailable = () => {
      if (!active) return;
      clearTimeout(timeout);
      map?.destroy();
      map = undefined;
      setReady(null);
      setFailed(true);
    };
    const element = host.current;
    if (!element) return;
    const start = new ResizeObserver(() => {
      if (!element.clientWidth || !element.clientHeight) return;
      start.disconnect();
      void loadMap()
        .then((sdk) => {
          if (!active) return;
          const instance = new sdk.Map(element, { resizeEnable: true });
          map = instance;
          timeout = window.setTimeout(unavailable, 12000);
          instance.on("complete", () => {
            if (active && map === instance) {
              clearTimeout(timeout);
              setReady({ map: instance, sdk });
            }
          });
          instance.on("error", unavailable);
        })
        .catch(unavailable);
    });
    start.observe(element);
    return () => {
      active = false;
      start.disconnect();
      clearTimeout(timeout);
      map?.destroy();
    };
  }, []);

  useEffect(() => {
    if (!ready || !host.current) return;
    const { map, sdk } = ready;
    map.clearMap();
    const elements = markerElements.current;
    elements.clear();
    const path: Position[] = [];
    const markers = day.items.flatMap(({ poi }) => {
      if (!poi) return [];
      const { longitude, latitude } = poi.coordinate;
      const position: Position = [longitude, latitude];
      path.push(position);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "pin-number";
      button.textContent = String(path.length);
      button.setAttribute("aria-label", `标记 ${path.length}：${poi.name}`);
      button.onclick = (event) => {
        event.stopPropagation();
        select.current(poi.id);
      };
      elements.set(poi.id, button);
      return [new sdk.Marker({ position, content: button })];
    });
    if (path.length > 1)
      map.add([
        new sdk.Polyline({
          path,
          strokeStyle: "dashed",
          strokeWeight: 3,
          strokeColor: "#315c48",
        }),
      ]);
    map.add(markers);
    const fit = () => {
      if (host.current?.clientWidth && markers.length)
        map.setFitView(markers, true, [48, 48, 48, 48], 16);
    };
    const observer = new ResizeObserver(fit);
    observer.observe(host.current);
    fit();
    return () => {
      observer.disconnect();
      elements.clear();
    };
  }, [day, ready]);

  useEffect(() => {
    for (const [id, button] of markerElements.current) {
      button.setAttribute("aria-pressed", String(id === selected));
      button.classList.toggle("amap-pin-selected", id === selected);
    }
  }, [day, ready, selected]);

  return (
    <div className="amap-frame">
      {!ready && (
        <p className="map-placeholder" role="status">
          {failed ? "地图加载失败，仍可查看文本行程。" : "正在加载地图…"}
        </p>
      )}
      <div
        ref={host}
        className="amap-canvas"
        style={!ready ? { visibility: "hidden" } : undefined}
        aria-hidden={!ready}
      />
    </div>
  );
}
