import { Inbox, Landmark, LayoutDashboard, Settings, Sun } from "lucide-react";
import { type ReactNode, useId, useState } from "react";
import {
  Alert,
  BottomTabs,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  EmptyState,
  ErrorState,
  FormField,
  Input,
  type NavItem,
  PageHeader,
  Sidebar,
  STATUS_ICONS,
  StatusBadge,
  type StatusKey,
  toast,
} from "@/shared/ui";

// DESIGN 16: the style guide shows every token and component with sample data. This page is
// registered only in development builds (app/router.tsx), so a production bundle has none of it.
// The token lists below follow theme.css, and DesignPage.test.tsx fails when they drift apart.

const TOKEN_GROUPS: { title: string; tokens: string[] }[] = [
  { title: "Surfaces", tokens: ["--background", "--card", "--popover", "--surface-3"] },
  {
    title: "Text",
    tokens: [
      "--foreground",
      "--muted-foreground",
      "--subtle-foreground",
      "--card-foreground",
      "--popover-foreground",
    ],
  },
  {
    title: "Neutral actions",
    tokens: [
      "--primary",
      "--primary-hover",
      "--primary-pressed",
      "--primary-foreground",
      "--secondary",
      "--secondary-foreground",
      "--muted",
      "--accent",
      "--accent-foreground",
    ],
  },
  {
    title: "Ember",
    tokens: ["--ember", "--ember-hover", "--ember-pressed", "--on-ember", "--ember-wash", "--destructive"],
  },
  { title: "Lines", tokens: ["--border", "--border-strong", "--input", "--ring"] },
  {
    title: "Charts",
    tokens: [
      "--chart-1",
      "--chart-2",
      "--chart-3",
      "--chart-4",
      "--chart-grid",
      "--chart-axis",
      "--ramp-1",
      "--ramp-2",
      "--ramp-3",
      "--ramp-4",
      "--ramp-5",
      "--ramp-6",
      "--ramp-7",
    ],
  },
  {
    title: "Material",
    tokens: ["--card-top", "--card-bottom", "--card-highlight", "--glass", "--glass-border", "--scrim"],
  },
  {
    title: "Sidebar",
    tokens: [
      "--sidebar",
      "--sidebar-foreground",
      "--sidebar-primary",
      "--sidebar-primary-foreground",
      "--sidebar-accent",
      "--sidebar-accent-foreground",
      "--sidebar-border",
      "--sidebar-ring",
    ],
  },
];

const TYPE_SCALE = [
  { name: "hero", className: "text-hero" },
  { name: "figure", className: "text-figure" },
  { name: "title", className: "text-title" },
  { name: "heading", className: "text-heading" },
  { name: "body", className: "text-body" },
  { name: "label", className: "text-label" },
  { name: "caption", className: "text-caption" },
] as const;

const VARIANTS = ["primary", "secondary", "ghost", "destructive", "link"] as const;
const SIZES = ["sm", "md", "lg"] as const;

const STATUS_SAMPLES: { status: StatusKey; label: string }[] = [
  { status: "critical", label: "Overdue" },
  { status: "attention", label: "Over by 120 AED" },
  { status: "positive", label: "Reconciled" },
  { status: "info", label: "Draft" },
  { status: "pending", label: "Processing" },
  { status: "stale", label: "Rate from 3 Dec" },
  { status: "incomplete", label: "Incomplete" },
];

const NAV_SAMPLE: NavItem[] = [
  { to: "/", label: "Today", icon: Sun, badge: 3 },
  // This page is /_design, so this item shows the active state.
  { to: "/_design", label: "Dashboard", icon: LayoutDashboard },
  { to: "/accounts", label: "Accounts", icon: Landmark },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Section({ title, children }: { title: string; children: ReactNode }) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-4">
      <h2 id={headingId} className="text-heading text-foreground">
        {title}
      </h2>
      {children}
    </section>
  );
}

function Swatch({ token }: { token: string }) {
  return (
    <li className="flex items-center gap-3">
      <div
        data-token={token}
        className="size-10 shrink-0 rounded-md border border-border-strong"
        style={{ backgroundColor: `var(${token})` }}
      />
      <code className="text-caption text-muted-foreground">{token}</code>
    </li>
  );
}

function DialogDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => {
          setOpen(true);
        }}
      >
        Open dialog
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Sign out everywhere</DialogTitle>
            <DialogDescription>
              This ends every session except this one. You will sign in again on your other devices.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="secondary"
              onClick={() => {
                setOpen(false);
              }}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setOpen(false);
              }}
            >
              Sign out everywhere
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function DesignPage() {
  return (
    <main data-design-guide className="mx-auto flex max-w-360 flex-col gap-12 p-4 md:p-8">
      <PageHeader title="Style guide" actions={<StatusBadge status="info" label="Development only" />} />

      <Section title="Colour tokens">
        <div className="flex flex-col gap-6">
          {TOKEN_GROUPS.map((group) => (
            <div key={group.title} className="flex flex-col gap-3">
              <h3 className="text-label text-muted-foreground">{group.title}</h3>
              <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {group.tokens.map((token) => (
                  <Swatch key={token} token={token} />
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Type scale">
        <ul className="flex flex-col gap-3">
          {TYPE_SCALE.map((step) => (
            <li key={step.name} className="flex items-baseline gap-4">
              <code className="w-20 shrink-0 text-caption text-muted-foreground">{step.name}</code>
              <span className={step.className}>Net worth, this month</span>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Surfaces">
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="surface-card p-5 text-body">surface-card</div>
          <div className="surface-flat p-5 text-body">surface-flat</div>
          <div className="surface-glass rounded-full px-5 py-3 text-body">surface-glass</div>
        </div>
      </Section>

      <Section title="Button">
        <div className="flex flex-col gap-4">
          {SIZES.map((size) => (
            <div key={size} className="flex flex-wrap items-center gap-3">
              <code className="w-8 text-caption text-muted-foreground">{size}</code>
              {VARIANTS.map((variant) => (
                <Button key={variant} variant={variant} size={size}>
                  {variant}
                </Button>
              ))}
              <Button size={size} disabled>
                disabled
              </Button>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Input and FormField">
        <div className="grid gap-6 md:grid-cols-2">
          <FormField label="Login" description="The login you chose when you set up Kanakkupilla.">
            <Input placeholder="owner" autoComplete="off" />
          </FormField>
          <FormField label="Password" error="Enter your password.">
            <Input type="password" autoComplete="off" />
          </FormField>
          <FormField label="Disabled field">
            <Input disabled defaultValue="Read only" />
          </FormField>
        </div>
      </Section>

      <Section title="Dialog">
        <div>
          <DialogDemo />
        </div>
      </Section>

      <Section title="Toaster">
        <div className="flex flex-wrap gap-3">
          <Button
            variant="secondary"
            onClick={() => {
              toast.success("Settings saved");
            }}
          >
            Show success toast
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              toast.error("Could not save your settings", { description: "Reference 01JEXAMPLE0000000000000" });
            }}
          >
            Show error toast
          </Button>
        </div>
        <p className="max-w-[72ch] text-caption text-muted-foreground">
          The app mounts one Toaster in its providers. A page raises a toast with <code>toast</code>.
        </p>
      </Section>

      <Section title="StatusBadge">
        <div className="flex flex-wrap gap-3">
          {STATUS_SAMPLES.map((sample) => (
            <StatusBadge key={sample.status} status={sample.status} label={sample.label} />
          ))}
        </div>
        <p className="max-w-[72ch] text-caption text-muted-foreground">
          Icons by status: {Object.keys(STATUS_ICONS).join(", ")}.
        </p>
      </Section>

      <Section title="Alert">
        <div className="grid gap-3 md:grid-cols-2">
          <Alert tone="critical" title="Sign-in failed">
            Check your login, password and code, then try again.
          </Alert>
          <Alert tone="attention" title="Check the date">
            This date is more than a month ago.
          </Alert>
          <Alert tone="positive" title="Password changed">
            Your other sessions are signed out.
          </Alert>
          <Alert tone="info" title="Draft saved" />
        </div>
      </Section>

      <Section title="EmptyState">
        <div className="surface-flat">
          <EmptyState icon={Inbox} message="You have no accounts yet." action={<Button>Add an account</Button>} />
        </div>
      </Section>

      <Section title="ErrorState">
        <div className="surface-flat">
          <ErrorState
            title="Accounts did not load"
            nextStep="Try again in a minute. If it keeps failing, give support the correlation ID."
            correlationId="01JEXAMPLE0000000000000"
          />
        </div>
      </Section>

      <Section title="Sidebar">
        <div className="flex h-96 overflow-hidden rounded-lg border border-border">
          <Sidebar items={NAV_SAMPLE} className="h-full" />
        </div>
      </Section>

      <Section title="BottomTabs">
        <div className="max-w-sm overflow-hidden rounded-lg border border-border">
          <BottomTabs items={NAV_SAMPLE} />
        </div>
      </Section>

      <Section title="PageHeader">
        <div className="surface-flat p-5">
          <PageHeader title="Accounts" actions={<Button size="sm">Add an account</Button>} />
        </div>
      </Section>
    </main>
  );
}
