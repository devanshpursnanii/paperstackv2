export default function SectionHeading({
  number,
  title,
  description,
}: {
  number: string;
  title: string;
  description?: string;
}) {
  return (
    <div className="about-section-heading">
      <span className="about-section-number">{number}</span>
      <div>
        <h2 className="about-section-title">{title}</h2>
        {description ? <p className="about-section-description">{description}</p> : null}
      </div>
    </div>
  );
}

