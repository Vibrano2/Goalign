import LegalLayout, { H2 } from './LegalLayout';

const AccountDeletion = () => (
  <LegalLayout title="Account Deletion">
    <p className="mb-6">
      Self-service account deletion is not available yet. Deletion is handled by
      support until it is.
    </p>
    <H2>How to request deletion</H2>
    <p className="mb-6">
      Email <a href="mailto:support@goaling.us" className="font-semibold text-secondary underline">support@goaling.us</a>{' '}
      from the email address on your account with the subject "Delete my
      account". We may ask you to confirm your identity before deleting
      anything, to stop someone else deleting your account.
    </p>
    <H2>Before you ask</H2>
    <ul className="list-disc pl-6 mb-6 space-y-2">
      <li>Withdraw or settle any balance you want to keep, where withdrawal is available. Deleting an account with a balance may make that balance unrecoverable.</li>
      <li>Save any records you need. Deleted account data may not be recoverable.</li>
    </ul>
    <H2>What happens next</H2>
    <p className="mb-6">
      We will confirm when deletion is complete or explain if some records must
      be kept for legal, security or accounting reasons. No deletion timeline is
      promised.
    </p>
  </LegalLayout>
);
export default AccountDeletion;
