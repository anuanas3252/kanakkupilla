import { createRoute } from "@tanstack/react-router";
import { ChangePasswordForm } from "@/features/settings/components/ChangePasswordForm";
import { RecoveryCodesPanel } from "@/features/settings/components/RecoveryCodesPanel";
import { SessionsTable } from "@/features/settings/components/SessionsTable";
import { SignOutButton } from "@/features/settings/components/SignOutButton";
import { TotpEnrolmentPanel } from "@/features/settings/components/TotpEnrolmentPanel";
import { StepUpProvider } from "@/features/settings/useStepUp";
import { PageHeader } from "@/shared/ui";
import { authenticatedRoute } from "../_authenticated";

// The security settings (ACC-03, SEC-05): one card for each concern. The credential changes need a
// recent step-up, and one dialog serves all of them.
function SecurityPage() {
  return (
    <StepUpProvider>
      <PageHeader title="Security" actions={<SignOutButton />} />
      <div className="flex max-w-3xl flex-col gap-6">
        <SessionsTable />
        <ChangePasswordForm />
        <RecoveryCodesPanel />
        <TotpEnrolmentPanel />
      </div>
    </StepUpProvider>
  );
}

export const securityRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/settings/security",
  component: SecurityPage,
});
