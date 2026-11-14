import type { SVGProps } from "react";

export type IconName = "dashboard" | "jobs" | "assistant" | "reports" | "clients" | "settings" | "logout" | "ship" | "send" | "sparkles" | "file" | "check" | "plus" | "clock" | "x";

const paths: Record<IconName, React.ReactNode> = {
  dashboard: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="5" rx="1.5" /><rect x="13.5" y="11.5" width="7" height="9" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /></>,
  jobs: <><path d="M4 7.5h16v12H4z" /><path d="M9 7.5V5h6v2.5M4 12h16m-10 0v2h4v-2" /></>,
  assistant: <><path d="M12 3.5a8.5 8.5 0 0 0-7.3 12.9L4 20l3.8-.8A8.5 8.5 0 1 0 12 3.5Z" /><path d="m12 7 .8 2.2L15 10l-2.2.8L12 13l-.8-2.2L9 10l2.2-.8L12 7Zm4 6 .5 1.5L18 15l-1.5.5L16 17l-.5-1.5L14 15l1.5-.5L16 13Z" /></>,
  reports: <><path d="M4 19.5h16" /><path d="M6.5 16V11m5 5V6m5 10V9" /><path d="m5 8 5-3 5 2 4-3" /></>,
  clients: <><circle cx="9" cy="8" r="3.25" /><path d="M3.5 19v-1.2a5.5 5.5 0 0 1 11 0V19h-11Z" /><path d="M16 5.2a3.2 3.2 0 0 1 0 6.1m2 2.2a4 4 0 0 1 2.5 3.7V19h-3" /></>,
  settings: <><path d="M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z" /><path d="m19.2 13.5 1.1.8-1.4 2.4-1.3-.5a7.9 7.9 0 0 1-1.6.9l-.2 1.4h-2.8l-.3-1.4a7.8 7.8 0 0 1-1.7-.9l-1.3.5-1.4-2.4 1.1-.8a7.5 7.5 0 0 1 0-1.9l-1.1-.8 1.4-2.4 1.3.5a7.8 7.8 0 0 1 1.7-.9l.3-1.4h2.8l.2 1.4a7.9 7.9 0 0 1 1.6.9l1.3-.5 1.4 2.4-1.1.8a7.5 7.5 0 0 1 0 1.9Z" transform="translate(-1 -1)" /></>,
  logout: <><path d="M10 4H5.5v16H10" /><path d="M13.5 8.5 18 12l-4.5 3.5M8 12h10" /></>,
  ship: <><path d="M3 13.5 12 9l9 4.5-1.5 4H4.5L3 13.5Z" /><path d="M7 11V5h10v6M10 5V3.5h4V5M4.5 20c1.2-1 2.2-1 3.5 0s2.3 1 4 0 2.7-1 4 0 2.3 1 3.5 0" /></>,
  send: <><path d="m4 4 16 8-16 8 3-8-3-8Z" /><path d="M7 12h13" /></>,
  sparkles: <><path d="m12 3 1.6 5.4L19 10l-5.4 1.6L12 17l-1.6-5.4L5 10l5.4-1.6L12 3Z" /><path d="m19 15 .7 2.3L22 18l-2.3.7L19 21l-.7-2.3L16 18l2.3-.7L19 15ZM5 3l.5 1.5L7 5l-1.5.5L5 7l-.5-1.5L3 5l1.5-.5L5 3Z" /></>,
  file: <><path d="M6 3.5h8l4 4V20H6z" /><path d="M14 3.5V8h4M9 12h6m-6 3.5h6" /></>,
  check: <path d="m5 12.5 4.2 4L19 7" />,
  plus: <><path d="M12 5v14M5 12h14" /></>,
  clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3.5 2" /></>,
  x: <><path d="m6 6 12 12M18 6 6 18" /></>,
};

export function Icon({ name, size = 20, ...props }: SVGProps<SVGSVGElement> & { name: IconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...props}>{paths[name]}</svg>;
}

export function BrandMark({ size = 40 }: { size?: number }) {
  return <span className="brand-mark" aria-hidden="true"><Icon name="ship" size={size * 0.58} /></span>;
}
