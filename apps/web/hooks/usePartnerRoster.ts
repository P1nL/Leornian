import type { PartnerInfo } from "@/lib/partners-api";

// Partners are not a selectable responder in the programming workspace.
const roster = { partners: [] as PartnerInfo[], loading: false, error: false };

export function usePartnerRoster(_enabled = true) {
  return roster;
}

export function usePartner(_id: string | null | undefined): PartnerInfo | undefined {
  return undefined;
}
