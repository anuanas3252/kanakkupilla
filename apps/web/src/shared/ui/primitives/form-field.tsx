import { cloneElement, type ReactElement, useId } from "react";
import { Icon, STATUS_ICONS } from "../icons";
import { Label } from "./label";

// The props FormField sets on its control. Input and every other form control take them.
interface ControlProps {
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean | "true" | "false";
}

export interface FormFieldProps {
  label: string;
  description?: string;
  error?: string;
  // Exactly one control. FormField wires its id, aria-describedby and aria-invalid.
  children: ReactElement<ControlProps>;
}

// A visible label, help text and a field-level error around one control (DESIGN 9.1, UX-05).
// The error sits under the field with an icon and ember text, and it is linked to the control
// through aria-describedby. Valid input stays as it is.
export function FormField({ label, description, error, children }: FormFieldProps) {
  const generatedId = useId();
  const controlId = children.props.id ?? generatedId;
  const descriptionId = `${controlId}-description`;
  const errorId = `${controlId}-error`;

  const describedBy = [
    children.props["aria-describedby"],
    description === undefined ? undefined : descriptionId,
    error === undefined ? undefined : errorId,
  ]
    .filter((id) => id !== undefined)
    .join(" ");

  const wiring: ControlProps = { id: controlId };
  if (describedBy !== "") {
    wiring["aria-describedby"] = describedBy;
  }
  if (error !== undefined) {
    wiring["aria-invalid"] = true;
  }

  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={controlId}>{label}</Label>
      {cloneElement(children, wiring)}
      {description !== undefined && (
        <p className="max-w-[72ch] text-caption text-muted-foreground">
          <span id={descriptionId}>{description}</span>
        </p>
      )}
      {error !== undefined && (
        <p className="flex items-start gap-1.5 text-caption text-ember">
          <Icon icon={STATUS_ICONS.attention} size="sm" />
          <span id={errorId}>{error}</span>
        </p>
      )}
    </div>
  );
}
