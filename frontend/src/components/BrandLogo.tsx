import logo from '../assets/tuleeni-logo.png'

/** The Home's own logo. The words beside it say what the system is, so the image is decorative
 * for screen readers (empty alt) and is never the only label. */
export function BrandLogo({ size = 'md' }: { size?: 'sm' | 'md' | 'lg' }) {
  return (
    <img className={`brand-logo brand-logo-${size}`} src={logo} alt="" width={608} height={473} />
  )
}
