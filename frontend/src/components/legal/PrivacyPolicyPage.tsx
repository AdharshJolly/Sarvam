import { LegalLayout, LegalSection } from "./LegalLayout";

export function PrivacyPolicyPage() {
  return (
    <LegalLayout
      title="Privacy"
      intro="What Sarvam stores about you and your research, who else receives it, and how to delete it."
    >
      <LegalSection title="What we store">
        <ul>
          <li>
            <strong>Your account:</strong> email address, display name, a salted password hash (PBKDF2-HMAC), and the times
            you created the account and last signed in. We never store your password itself.
          </li>
          <li>
            <strong>Sign-in sessions:</strong> a hash of each session token, with its creation and expiry time. A session
            lasts 7 days.
          </li>
          <li>
            <strong>Your research runs:</strong> the question you asked, the sources found and their stored passages, the
            claims and quotes extracted, the event log of the run, cost and token counts, and the report.
          </li>
        </ul>
        <p>
          All of this sits in the database of the deployment you are using. Your password and account details are not part
          of what is sent to the services below.
        </p>
      </LegalSection>

      <LegalSection title="Who else receives your data">
        <p>To answer a question, Sarvam sends parts of it to outside services. Which ones depends on how the deployment is configured:</p>
        <ul>
          <li>
            <strong>A search provider</strong> (Tavily or Exa) receives the search queries Sarvam writes from your question.
          </li>
          <li>
            <strong>A language-model provider</strong> (an OpenAI-compatible API such as OpenAI, OpenRouter or Groq) receives
            your question and the source text it needs to read, in order to plan, extract, verify and write.
          </li>
          <li>
            <strong>The websites it cites</strong> are fetched directly, like any visitor. They see the request, not your
            account.
          </li>
        </ul>
        <p>
          Those providers have their own terms and retention rules, and we do not control them. Do not put information in a
          question that you are not allowed to share with them.
        </p>
      </LegalSection>

      <LegalSection title="Who can see your runs">
        <p>
          A run you start while signed in belongs to you. Only you and the deployment&apos;s administrators can open it.
          Administrators can also see account details such as email address, role and spend.
        </p>
      </LegalSection>

      <LegalSection title="What we do not do">
        <ul>
          <li>No advertising, and no analytics or tracking scripts.</li>
          <li>We do not sell your data.</li>
          <li>We do not use your questions or reports to train models. Sarvam does not train models.</li>
        </ul>
      </LegalSection>

      <LegalSection title="Deleting your data">
        <p>
          On your <a href="#/account">Account page</a> you can delete your account. That removes your user record and every
          session. <strong>It does not delete your runs.</strong> They stay in the database with your identity removed, so
          they can no longer be linked to you. If you need a run removed outright, ask the deployment&apos;s operator.
        </p>
        <p>You can also change your display name and password on the Account page.</p>
      </LegalSection>

      <LegalSection title="Storage in your browser">
        <p>
          Sarvam keeps your sign-in token and a few display settings in your browser&apos;s local storage. It sets no
          cookies. Details are on the <a href="#/cookies">Cookies page</a>.
        </p>
      </LegalSection>

      <LegalSection title="Who runs this">
        <p>
          Sarvam is software, and each deployment has an operator who is responsible for its database and settings. This
          page describes what the software does. It does not name that operator. If you reached Sarvam through a person or
          organisation, contact them with questions about your data.
        </p>
      </LegalSection>
    </LegalLayout>
  );
}
