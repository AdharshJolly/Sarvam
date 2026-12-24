import { useEffect } from "react";
import { useAuth } from "../../state/useAuth";
import { AuthLayout } from "./AuthLayout";
import { SignInForm } from "./SignInForm";

/** Back to the page that asked for an account, else the workspace. */
export function goAfterAuth() {
  const dest = sessionStorage.getItem("sarvam_auth_redirect") || "#/workspace";
  sessionStorage.removeItem("sarvam_auth_redirect");
  window.location.hash = dest;
}

export function SignInPage() {
  const { user } = useAuth();
  useEffect(() => {
    if (user) goAfterAuth();
  }, [user]);
  return (
    <AuthLayout
      title="Sign in"
      intro="Open your research runs, reports and their evidence."
      footer={
        <>
          No account yet?{" "}
          <a href="#/register" className="font-semibold text-brand underline">
            Create one
          </a>
        </>
      }
    >
      <SignInForm idPrefix="signin" submitLabel="Sign in" />
    </AuthLayout>
  );
}
