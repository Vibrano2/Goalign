import LegalLayout, { H2 } from './LegalLayout';

const RefundPolicy = () => (
  <LegalLayout title="Refund Policy">
    <p className="mb-6">
      Crypto transfers and completed trades generally cannot be reversed. This
      page explains how to ask for help; it does not promise a refund.
    </p>
    <H2>What may be refundable</H2>
    <ul className="list-disc pl-6 mb-6 space-y-2">
      <li>Duplicate or clearly mistaken charges made by Goalign itself, if confirmed on review.</li>
      <li>Paid packages that were never activated, if confirmed on review.</li>
    </ul>
    <H2>What is not refundable</H2>
    <ul className="list-disc pl-6 mb-6 space-y-2">
      <li>Losses from price movements, trading, earn, invest or copy products.</li>
      <li>Crypto sent to a wrong external address, or completed on-chain withdrawals.</li>
      <li>Fees for services already provided, unless required otherwise by applicable law.</li>
    </ul>
    <H2>How to request a review</H2>
    <p className="mb-6">
      Email <a href="mailto:support@goaling.us" className="font-semibold text-secondary underline">support@goaling.us</a>{' '}
      from your account email with the date, amount, asset and any transaction
      reference. We will review and reply. Sending a request does not guarantee
      a refund, and no refund timeline is promised.
    </p>
  </LegalLayout>
);
export default RefundPolicy;
