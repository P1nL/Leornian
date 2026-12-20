import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Catalog } from "@/lib/model-catalog-types";
import { providerRegistry } from "@/lib/provider-registry";
import { ServicePricing } from "@/leornian/ServicePricing";
import { serviceQuantities } from "@/leornian/service-pricing";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ i18n: { language: "en" } }) }));
vi.mock("@/components/settings/shared", () => ({ inputClass: "", selectClass: "", subPanelClass: "" }));
vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ mutateCatalog: (change: (next: Catalog) => void) => change(catalog) }),
}));

const empty = () => ({ profiles: [], active_profile_id: null });
const catalog: Catalog = {
  version: 1,
  connections: [{ id: "school", name: "School", provider: "custom", api_key: "", base_url: "", api_version: "" }],
  services: {
    llm: empty(), task: empty(), tts: empty(), stt: empty(), embedding: empty(),
    search: empty(), imagegen: empty(), videogen: empty(),
  },
};

it("stores separate prices for shared model IDs, clearing the price on a unit change", () => {
  const [source] = providerRegistry(catalog);
  const row = (service: string) => <ServicePricing source={source} service={service} model="shared" />;
  const view = render(row("tts"));
  fireEvent.change(screen.getByLabelText("Price"), { target: { value: "2.5" } });
  view.rerender(row("stt"));
  expect(screen.getByLabelText("Price")).toHaveValue(null);
  fireEvent.change(screen.getByLabelText("Price"), { target: { value: "0" } });
  view.rerender(row("tts"));
  expect(screen.getByLabelText("Price")).toHaveValue(2.5);
  fireEvent.change(screen.getByLabelText("Billing unit"), { target: { value: "requests" } });
  expect(source.source.service_rates?.tts?.shared.price).toBeUndefined();
  expect(source.source.service_rates?.stt?.shared.price).toBe(0);
  view.rerender(row("search"));
  fireEvent.change(screen.getByLabelText("Price"), { target: { value: "3" } });
  expect(source.source.service_rates?.search?.[""]).toEqual({ currency: "USD", unit: "requests", price: 3 });
  expect(serviceQuantities({ audio_seconds: 1.5 }, true)).toBe("1.5 秒音频");
});
