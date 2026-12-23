export type ContactLink = { label: string; href: string; note: string; value?: string };

function getHref(link: ContactLink): string {
  if (link.label === "Email" && link.href && !link.href.startsWith("mailto:")) {
    return `mailto:${link.href}`;
  }
  return link.href;
}

export default function ContactLinks({ links }: { links: ContactLink[] }) {
  return (
    <ul className="about-contact-list">
      {links.map((link) => {
        const href = getHref(link);
        const opensExternally = href.startsWith("https://") || href.startsWith("http://");
        return (
          <li key={link.label}>
            <span className="about-contact-label">{link.label}</span>
            {href ? (
              <a href={href} target={opensExternally ? "_blank" : undefined} rel={opensExternally ? "noreferrer" : undefined}>
                {link.value ?? "Open link"}{opensExternally ? <span aria-hidden="true"> ↗</span> : null}
              </a>
            ) : (
              <span className="about-contact-placeholder">{link.note}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

