import { Activity, Boxes, FolderTree, GitBranch, LayoutDashboard, MessageSquare, Network, Settings, type LucideIcon } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  needsRepo?: boolean;
  shortcut?: string;
}

export const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, shortcut: "G D" },
  { href: "/repositories", label: "Repositories", icon: Boxes, shortcut: "G R" },
  { href: "/chat", label: "AI Chat", icon: MessageSquare, needsRepo: true, shortcut: "G C" },
  { href: "/explorer", label: "Repository Explorer", icon: FolderTree, needsRepo: true, shortcut: "G E" },
  { href: "/dependencies", label: "Dependencies", icon: Network, needsRepo: true },
  { href: "/git-history", label: "Git History", icon: GitBranch, needsRepo: true, shortcut: "G H" },
  { href: "/reflections", label: "Reflections", icon: Activity, needsRepo: true },
  { href: "/settings", label: "Settings", icon: Settings },
];
