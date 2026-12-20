import { resolve } from "node:path";

export const web = import.meta.dirname;
export const root = resolve(web, "../..");
export const courseUI = resolve(root, "packages/course-ui");
