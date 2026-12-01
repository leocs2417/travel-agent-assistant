"use client";

import { useRef, useState } from "react";
import { Button, Select } from "@douyinfe/semi-ui-19";
import { MapPin } from "lucide-react";
import {
  cityChoices,
  destinationsByProvince,
  matchesDestination,
  popularDestinations,
} from "./cities";

const options = Array.from(destinationsByProvince, ([province, cities]) => (
  <Select.OptGroup key={province} label={province}>
    {cities.map((city) => (
      <Select.Option key={city} value={city} label={city} />
    ))}
  </Select.OptGroup>
));

export function DestinationSelect({
  value,
  error,
  onChange,
  onBlur,
}: {
  value: string;
  error?: string;
  onChange: (city: string) => void;
  onBlur: () => void;
}) {
  const ref = useRef<Select<string>>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const [searching, setSearching] = useState(false);
  const choices = cityChoices(value);
  const selected = choices.length === 1 ? choices[0] : undefined;

  function chooseOrClear(city: string) {
    onChange(city);
    ref.current?.close();
    wrapper.current?.querySelector<HTMLElement>("#city")?.focus();
  }

  return (
    <div ref={wrapper} className="min-w-0">
      <Select<string>
        ref={ref}
        id="city"
        className="destination-select w-full min-w-0"
        aria-labelledby="city-label"
        aria-describedby={error ? "city-error" : undefined}
        aria-invalid={!!error}
        aria-required
        value={selected}
        onSelect={(city) => {
          if (typeof city === "string") onChange(city);
        }}
        onBlur={onBlur}
        placeholder="请选择旅行目的地"
        prefix={<MapPin className="mx-3" size={17} aria-hidden />}
        validateStatus={error ? "error" : "default"}
        ellipsisTrigger
        dropdownMatchSelectWidth
        dropdownClassName="destination-dropdown"
        maxHeight={240}
        searchPosition="dropdown"
        searchPlaceholder="搜索中文、拼音或首字母"
        filter={(query, option) =>
          typeof option.value === "string" &&
          matchesDestination(query, option.value)
        }
        onSearch={(query) => setSearching(!!query.trim())}
        onDropdownVisibleChange={(open) => {
          if (!open) setSearching(false);
        }}
        emptyContent={
          <p className="px-2 py-3">未找到匹配城市，试试其他关键词。</p>
        }
        outerTopSlot={
          !searching && (
            <section aria-label="热门目的地" className="destination-popular">
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="text-sm font-semibold">热门目的地</p>
                {selected && (
                  <Button theme="borderless" onClick={() => chooseOrClear("")}>
                    清除选择
                  </Button>
                )}
              </div>
              <div className="flex flex-wrap gap-1">
                {popularDestinations.map((city) => (
                  <Button
                    key={city}
                    theme="light"
                    onClick={() => chooseOrClear(city)}
                  >
                    {city}
                  </Button>
                ))}
              </div>
            </section>
          )
        }
      >
        {options}
      </Select>
    </div>
  );
}
