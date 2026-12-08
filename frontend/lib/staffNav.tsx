"use client";

import { Analytics, Building, Catalog, Chat, Dashboard, Document, Folder, Settings, Task, UserFollow, UserMultiple } from "@/components/icons";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useApi } from "@/lib/useApi";

export type StaffLink = { href: string; label: string; icon: ReactNode; current: boolean };
export type StaffGroup = { id: string; label: string; links: StaffLink[] };

/** The staff workspace's pages, as this person may see them, in the groups the side menu and the phone menu show. */
export function useStaffGroups(): StaffGroup[] {
  const path = usePathname();
  const me = useApi("me", api.me);
  const { active } = useCounty();
  const access = useApi(me.data && active ? `access:${active.slug}` : null, api.access);   // a person with no role in the county gets an error here: no links
  const may = (action: string) => !!access.data?.actions.includes(action);
  const under = (href: string) => path === href || path.startsWith(`${href}/`);
  const link = (show: boolean, href: string, label: string, icon: ReactNode, current = under(href)): StaffLink[] => (show ? [{ href, label, icon, current }] : []);
  const groups: StaffGroup[] = [
    { id: "work", label: "Work", links: [
      ...link(!!access.data, "/", "Dashboard", <Dashboard size={20} aria-hidden />, path === "/"),
      ...link(!!access.data, "/projects", "Applications", <Folder size={20} aria-hidden />),
      ...link(may("task.read"), "/queue", "My work", <Task size={20} aria-hidden />),
      ...link(may("report.read"), "/reports", "Reports", <Analytics size={20} aria-hidden />),
    ] },
    // Only what this person can change: a page they could only look at is not in their menu.
    { id: "setup", label: "Review setup", links: [
      ...link(may("config.manage"), "/settings/permit-types", "Permit types", <Document size={20} aria-hidden />),
      ...link(may("queue.manage"), "/settings/queues", "Queues", <UserMultiple size={20} aria-hidden />),
      ...link(may("template.manage"), "/settings/templates", "Standard comments", <Chat size={20} aria-hidden />),
    ] },
    { id: "admin", label: "County", links: [
      ...link(may("member.manage"), "/members", "Members", <UserFollow size={20} aria-hidden />),
      ...link(may("settings.manage"), "/settings/county", "County settings", <Settings size={20} aria-hidden />),
      ...link(may("usage.read"), "/usage", "AI usage", <Catalog size={20} aria-hidden />),
    ] },
    { id: "platform", label: "Platform", links: [
      ...link(!!me.data?.is_platform_root, "/platform", "Counties", <Building size={20} aria-hidden />, path === "/platform"),
      ...link(!!me.data?.is_platform_root, "/platform/usage", "AI usage, all counties", <Analytics size={20} aria-hidden />),
    ] },
  ];
  return groups.filter((g) => g.links.length > 0);
}
