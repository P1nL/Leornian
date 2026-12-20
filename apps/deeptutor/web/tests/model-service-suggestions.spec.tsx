import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ProviderSource } from "@/lib/provider-registry";
import { useServiceSuggestions } from "@/leornian/ModelServiceSuggestions";
import { ModelServiceTypes } from "@/components/settings/ModelServiceTypes";
import { detectedServices, serviceCandidates, type ModelService } from "@/leornian/model-services";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en" } }) }));
vi.mock("@/components/settings/shared", () => ({ selectClass: "" }));
vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ providers: {}, connectionTargets: [] }),
}));

const provider: ProviderSource = {
  id: "connection:sample", provider: "custom", name: "Sample", ref: { connection_id: "sample" },
  source: {
    id: "sample", name: "Sample", provider: "custom", api_key: "", base_url: "", api_version: "",
    discovery: { status: "connected", selected_model_ids: ["speech", "vectors"], models: [
      { id: "speech", services: ["stt", "tts"] },
      { id: "vectors", services: ["embedding"] },
      { id: "unselected", services: ["imagegen"] },
    ] },
    service_overrides: { stt: { enabled: false } },
  },
};

function ServiceTypes() {
  const [kinds, change] = useState<ModelService[]>();
  const source = { ...provider, source: { ...provider.source, model_services: kinds && { speech: kinds } } };
  return <>
    <ModelServiceTypes source={source} model="speech" onChange={(_, next) => change(next)} />
    <output>{serviceCandidates(source, "embedding").join(",")}</output>
  </>;
}

it("honors the legacy service selection until the provider's choices are edited", () => {
  const discovery = provider.source.discovery!;
  expect(detectedServices(discovery)).toEqual(["stt", "tts", "embedding"]);
  expect(detectedServices({ ...discovery, service_model_ids: [] })).toEqual([]);
  expect(detectedServices({ ...discovery, service_model_ids: ["vectors"] })).toEqual(["embedding"]);
});

it("assigns multiple services per checked model and can restore automatic detection", () => {
  render(<ServiceTypes />);
  expect(screen.getByLabelText("Speech to text")).toBeChecked();
  expect(screen.getByLabelText("Text to speech")).toBeChecked();
  expect(screen.getByRole("status")).toHaveTextContent(/^vectors$/);
  fireEvent.click(screen.getByLabelText("Embedding models"));
  expect(screen.getByRole("status")).toHaveTextContent(/^speech,vectors$/);
  fireEvent.click(screen.getByRole("button", { name: "Detect automatically" }));
  expect(screen.getByRole("status")).toHaveTextContent(/^vectors$/);
  expect(serviceCandidates(provider, "imagegen")).toEqual([]);
  expect(serviceCandidates(provider, "stt")).toEqual([]);
  expect(provider.source.service_overrides).toEqual({ stt: { enabled: false } });
});

function Choices({ models }: { models: string[] }) {
  const discovery = { ...provider.source.discovery!, service_model_ids: [] };
  const { choices, control } = useServiceSuggestions({ ...provider, source: { ...provider.source, discovery } }, models);
  return <>{control}<output>{choices.join(",")}</output></>;
}

it("keeps a manual opt-out when the bulk selection grows", () => {
  const view = render(<Choices models={["speech"]} />);
  const suggestion = screen.getByRole("checkbox");
  expect(suggestion).toBeChecked();
  fireEvent.click(suggestion);
  view.rerender(<Choices models={["speech", "vectors"]} />);
  expect(suggestion).not.toBeChecked();
  expect(screen.getByRole("status")).toHaveTextContent(/^embedding$/);
});
