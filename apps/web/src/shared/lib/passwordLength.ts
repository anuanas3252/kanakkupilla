// The length of a password as the API counts it: code points after NFKC (the same rule as the
// server, so a form never refuses a password that the API accepts). The password is never trimmed
// or changed, so a space at either end counts. Every form that checks a password length uses this.
export function passwordLength(password: string): number {
  return Array.from(password.normalize("NFKC")).length;
}
