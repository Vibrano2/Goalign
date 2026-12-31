
export const ENTITY_NOTICE =
  'Draft notice: the operating entity, its registration details and the governing law are to be published before launch. Until they are published, treat this page as informational only and do not rely on Goalign as a regulated service.';

const LegalLayout = ({ title, children }) => (
  <div className="bg-background min-h-screen pb-20">
    <div className="bg-primary text-white pt-24 pb-16 px-4">
      <div className="container mx-auto max-w-4xl text-center">
        <h1 className="text-4xl md:text-5xl font-bold mb-4">{title}</h1>
        <p className="text-blue-100">Goalign (goaling.us)</p>
      </div>
    </div>
    <div className="container mx-auto max-w-4xl px-4 -mt-8 relative z-10">
      <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50 text-secondary leading-relaxed">
        <div className="bg-amber-50 border-l-4 border-amber-500 p-4 rounded-r-xl mb-8 text-sm text-amber-900">
          {ENTITY_NOTICE}
        </div>
        {children}
        <p className="mt-10 pt-6 border-t border-gray-100 text-sm">
          Questions: email{' '}
          <a href="mailto:support@goaling.us" className="font-semibold text-secondary underline">support@goaling.us</a>.
        </p>
      </div>
    </div>
  </div>
);

export const H2 = ({ children }) => (
  <h2 className="text-2xl font-bold text-primary mb-4 mt-8 first:mt-0">{children}</h2>
);

export default LegalLayout;
