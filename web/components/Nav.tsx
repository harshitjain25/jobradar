"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  ["/", "Market"],
  ["/matches", "Matches"],
  ["/apply", "Apply queue"],
  ["/tracker", "Tracker"],
  ["/profile", "Profile"],
] as const;

export function Nav() {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="Main">
      <span className="brand">JobRadar</span>
      {PAGES.map(([href, name]) => (
        <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
          {name}
        </Link>
      ))}
    </nav>
  );
}
