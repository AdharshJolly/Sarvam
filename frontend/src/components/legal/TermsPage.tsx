import { LegalLayout, LegalSection } from "./LegalLayout";

export function TermsPage() {
  return (
    <LegalLayout
      title="Terms"
      intro="The rules for using Sarvam, and what it does and does not promise about its output."
    >
      <LegalSection title="Using Sarvam">
        <p>
          By creating an account or running a question you agree to these terms. If you do not agree, do not use Sarvam.
          You are responsible for what you ask and for keeping your password private.
        </p>
      </LegalSection>

      <LegalSection title="What Sarvam does">
        <p>
          Sarvam researches a question on the public web and writes a report. Each claim in the report is tied to a stored
          passage and a verbatim quote from it. When the evidence is not enough, Sarvam stops and reports{" "}
          <strong>insufficient evidence</strong> instead of guessing. That is a result, not a failure.
        </p>
      </LegalSection>

      <LegalSection title="What it does not promise">
        <ul>
          <li>
            A quote matching its source does not make the source right. Sarvam checks that the words exist, not that the
            publisher is correct.
          </li>
          <li>Search coverage is limited. A report can miss relevant sources.</li>
          <li>
            Language models are used to plan, extract and write, and they can be wrong. Check the cited passages before you
            rely on a claim, especially in a brief for someone else.
          </li>
          <li>
            A run marked <strong>replay</strong> is a recording of an earlier run, not fresh research.
          </li>
          <li>Sarvam is not legal, medical, financial or other professional advice.</li>
        </ul>
      </LegalSection>

      <LegalSection title="Acceptable use">
        <ul>
          <li>Do not use Sarvam to break the law or to harass or harm anyone.</li>
          <li>Do not try to overload it, bypass its budgets or limits, or reach systems you are not meant to reach.</li>
          <li>Do not submit personal data about other people unless you have a lawful reason to.</li>
          <li>Do not share your account.</li>
        </ul>
        <p>
          Runs can be limited by cost quotas, and an administrator can disable an account that breaks these rules.
        </p>
      </LegalSection>

      <LegalSection title="Your content and the sources">
        <p>
          You keep your rights in the questions you write. Reports quote third-party sources, and that text belongs to its
          publishers. Quoting it in a brief is your responsibility, including any permission or attribution it needs. Every
          quote in a report links back to its source for that reason.
        </p>
      </LegalSection>

      <LegalSection title="Availability and liability">
        <p>
          Sarvam is provided as is, without a warranty of any kind. It may be unavailable, change or stop. To the extent the
          law allows, the operator is not liable for losses that come from relying on a report, or for outages or lost data.
          Nothing here limits liability that cannot be limited by law.
        </p>
      </LegalSection>

      <LegalSection title="Ending your use">
        <p>
          You can delete your account at any time from the <a href="#/account">Account page</a>. What that removes is
          explained in the <a href="#/privacy">Privacy page</a>. An administrator can disable an account that breaks these
          terms.
        </p>
      </LegalSection>

      <LegalSection title="Changes and the operator">
        <p>
          These terms can change. The date at the top shows when they were last reviewed. The deployment&apos;s operator
          decides which law and courts apply to it, and has not set them in this software. Ask the operator if that matters
          to you.
        </p>
      </LegalSection>
    </LegalLayout>
  );
}
