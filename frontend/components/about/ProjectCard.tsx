import type { PortfolioProject } from "@/content/about-content";

function ProjectLink({ label, href }: { label: string; href: string }) {
  if (!href.trim()) {
    return <span className="about-project-link about-project-link-placeholder">{label} · add link</span>;
  }

  return (
    <a className="about-project-link" href={href} target="_blank" rel="noreferrer">
      {label}<span aria-hidden="true"> ↗</span>
    </a>
  );
}

export default function ProjectCard({
  project,
  links,
}: {
  project: PortfolioProject;
  links: { github: string; demo: string };
}) {
  return (
    <article className="about-project-card">
      <div className="about-project-main">
        <div className="about-project-heading">
          <div>
            <p className="about-kicker">{project.eyebrow}</p>
            <h3 className="about-project-title">{project.name}</h3>
          </div>
          <div className="about-project-links" aria-label={`${project.name} links`}>
            <ProjectLink label="GitHub" href={links.github} />
            <ProjectLink label="Live demo" href={links.demo} />
          </div>
        </div>

        <div className="about-project-copy-grid">
          <div>
            <h4 className="about-small-heading">Problem</h4>
            <p>{project.problem}</p>
          </div>
          <div>
            <h4 className="about-small-heading">What I built</h4>
            <p>{project.built}</p>
          </div>
        </div>

        <div className="about-project-details">
          <h4 className="about-small-heading">Technical notes</h4>
          <ul>
            {project.technicalDetails.map((detail) => <li key={detail}>{detail}</li>)}
          </ul>
        </div>

        <div className="about-stack-block">
          <h4 className="about-small-heading">Stack</h4>
          <ul className="about-stack-list" aria-label={`${project.name} technology stack`}>
            {project.stack.map((technology) => <li key={technology}>{technology}</li>)}
          </ul>
        </div>

        <p className="about-project-outcome"><strong>Outcomes:</strong> {project.outcome}</p>
      </div>

      <aside className="about-project-workflow" aria-label={`${project.name} workflow`}>
        <p className="about-kicker">A workflow in four steps</p>
        <ol>
          {project.workflow.map((step) => (
            <li key={step.label}>
              <span className="about-workflow-label">{step.label}</span>
              <span className="about-workflow-detail">{step.detail}</span>
            </li>
          ))}
        </ol>
      </aside>
    </article>
  );
}

