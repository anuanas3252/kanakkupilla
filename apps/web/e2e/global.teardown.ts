// The teardown of the `stack-setup` project: it runs after the `stack` tests, pass or fail, and
// deletes the owner's credentials. `make test-e2e` then removes the stack that held the owner.
import { test as teardown } from "@playwright/test";
import { removeOwnerState } from "./stack";

teardown("forget the owner of the e2e stack", () => {
  removeOwnerState();
});
