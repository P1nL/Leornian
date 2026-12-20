import type { PartnerGroup } from "@/lib/partner-groups-api";

const roster = { groups: [] as PartnerGroup[], loading: false, error: false };

export function usePartnerGroups(_enabled = true) {
  return roster;
}
