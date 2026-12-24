import { runApi } from "../../api";
import { saveDraft } from "../../lib/digDeeper";
import { useAuth } from "../../state/useAuth";
import { AuthLayout } from "../auth/AuthLayout";
import { SignInForm } from "../auth/SignInForm";
import { AppHeader } from "../layout/AppHeader";
import { AskAndSearch, type AskSource } from "./AskPanel";

const EVERYTHING: AskSource = {
  key: "all",
  about: "your research",
  search: (q) => runApi.searchAll(q),
  list: () => runApi.listAllQuestions(),
  ask: (q) => runApi.askAll(q),
  blocked: null,
};

/** One question or search over all of a person's finished research (CL-47). */
export function AskPage() {
  const { user } = useAuth();
  if (!user) {
    return (
      <AuthLayout title="Ask your research" intro="Questions are answered from the research kept with your account." footer={null}>
        <SignInForm idPrefix="ask-login" submitLabel="Sign in to ask your research" />
      </AuthLayout>
    );
  }
  const research = (question: string) => {
    saveDraft({ question, scope: {}, fromRunId: "", researchType: "academic" });
    window.location.hash = "#/workspace";
  };
  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <AppHeader current="ask" />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-20 pt-10 sm:px-6">
        <h1 className="text-3xl font-bold tracking-tight">Ask your research</h1>
        <p className="mt-2 max-w-[65ch] text-text-muted">One question or search over everything your finished research has read.</p>
        <div className="mt-8">
          <AskAndSearch source={EVERYTHING} onResearch={research} />
        </div>
      </main>
    </div>
  );
}
