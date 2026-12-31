import LegalLayout, { H2 } from './LegalLayout';

const CookiePolicy = () => (
  <LegalLayout title="Cookie Policy">
    <p className="mb-6">
      This page explains the browser storage Goalign uses. It is an informational
      summary, not a claim of compliance with any specific law.
    </p>
    <H2>Storage we use</H2>
    <ul className="list-disc pl-6 mb-6 space-y-2">
      <li><strong>Sign-in tokens:</strong> if you choose "Remember me", your session token is kept in local storage so you stay signed in; otherwise it is kept in session storage and ends when the browser closes.</li>
      <li><strong>Preferences:</strong> your chosen display currency and market watchlist are saved in local storage on your device.</li>
      <li><strong>Essential operation:</strong> storage needed to keep the app working and secure.</li>
    </ul>
    <H2>What we do not do here</H2>
    <p className="mb-6">
      We do not use this storage to promise returns or to sell your personal data.
      Third-party services the app talks to (for example market data) may set
      their own storage under their own policies.
    </p>
    <H2>Controlling storage</H2>
    <p className="mb-6">
      You can clear site data in your browser settings at any time. Clearing it
      signs you out and resets saved preferences. Blocking storage may stop
      sign-in from working.
    </p>
  </LegalLayout>
);
export default CookiePolicy;
