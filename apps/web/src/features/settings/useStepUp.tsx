import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from "react";
import { StepUpDialog } from "./components/StepUpDialog";
import { isStepUpRequired } from "./failure";

export interface StepUp {
  // Runs `action`. When it fails with `step_up_required`, the owner proves password and code in a
  // dialog, and the action runs once more. It never runs a third time. When the owner cancels, or
  // the page goes away, the promise rejects with the problem of the first attempt.
  run: <T>(action: () => Promise<T>) => Promise<T>;
}

const StepUpContext = createContext<StepUp | null>(null);

interface Waiting {
  promise: Promise<boolean>;
  settle: (done: boolean) => void;
}

// Mounts the one step-up dialog of a page and gives its children `useStepUp`. The dialog opens only
// when an action needs it, and one dialog serves every action that waits for it. Nothing is
// optimistic: an action runs again only after the API accepted the step-up (FRE-07).
export function StepUpProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  // The control that started the action. It stays set after the dialog closes, because the dialog
  // gives focus back when it has closed.
  const [opener, setOpener] = useState<HTMLElement | null>(null);
  const current = useRef<Waiting | null>(null);

  // A page that goes away leaves nobody to ask, so a waiting action ends as a cancelled one.
  useEffect(
    () => () => {
      current.current?.settle(false);
      current.current = null;
    },
    [],
  );

  const stepUp = useMemo<StepUp>(() => {
    function ask(from: HTMLElement | null): Promise<boolean> {
      if (current.current !== null) {
        return current.current.promise;
      }
      let settle: (done: boolean) => void = () => undefined;
      const promise = new Promise<boolean>((resolve) => {
        settle = resolve;
      });
      current.current = { promise, settle };
      setOpener(from);
      setOpen(true);
      return promise;
    }

    return {
      async run<T>(action: () => Promise<T>): Promise<T> {
        // The control that started the action, which gets focus back when the dialog closes.
        const from = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        try {
          return await action();
        } catch (error) {
          if (!isStepUpRequired(error) || !(await ask(from))) {
            throw error;
          }
          return action();
        }
      },
    };
  }, []);

  function finish(done: boolean) {
    const ended = current.current;
    current.current = null;
    setOpen(false);
    ended?.settle(done);
  }

  return (
    <StepUpContext value={stepUp}>
      {children}
      <StepUpDialog
        open={open}
        returnFocusTo={opener}
        onSuccess={() => {
          finish(true);
        }}
        onCancel={() => {
          finish(false);
        }}
      />
    </StepUpContext>
  );
}

export function useStepUp(): StepUp {
  const stepUp = useContext(StepUpContext);
  if (stepUp === null) {
    throw new Error("useStepUp needs a StepUpProvider.");
  }
  return stepUp;
}
