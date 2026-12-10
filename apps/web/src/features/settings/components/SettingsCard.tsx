import { type ReactNode, useId } from "react";

export interface SettingsCardProps {
  title: string;
  description?: string;
  children: ReactNode;
}

// One concern of the settings page: a panel with a level-two heading, a line of help, and the
// controls (DESIGN 7: a work screen uses flat panels). The section is named by its heading.
export function SettingsCard({ title, description, children }: SettingsCardProps) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="surface-flat flex flex-col gap-4 p-6">
      <div className="flex flex-col gap-1">
        <h2 id={headingId} className="text-heading text-foreground">
          {title}
        </h2>
        {description !== undefined && (
          <p className="max-w-[72ch] text-body text-muted-foreground">{description}</p>
        )}
      </div>
      {children}
    </section>
  );
}
