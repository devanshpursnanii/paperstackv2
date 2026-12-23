import Link from "next/link";
import { aboutContent } from "@/content/about-content";
import { aboutLinks } from "@/content/about-links";
import ContactLinks from "@/components/about/ContactLinks";
import ProjectCard from "@/components/about/ProjectCard";
import SectionHeading from "@/components/about/SectionHeading";

export const metadata = {
  title: "About | PaperStack",
  description: "An introduction to the engineer behind PaperStack and selected work.",
};

export default function AboutPage() {
  const projects = [...aboutContent.projects, ...aboutContent.additionalProjects];

  return (
    <main className="about-page" id="top">
      <div className="about-shell">
        <header className="about-masthead">
          <Link className="about-wordmark" href="/" aria-label="PaperStack home">PS<span>.</span></Link>
          <nav className="about-nav" aria-label="About page navigation">
            <a href="#about">Intro</a><a href="#projects">Architecture</a><a href="#about-me">About me</a><a href="#contact">Contact</a>
          </nav>
        </header>

        <section className="about-hero" id="about" aria-labelledby="about-title">
          <div className="about-hero-copy">
            <p className="about-kicker">{aboutContent.roleLine}</p>
            <h1 id="about-title">{aboutContent.headline}</h1>
            <div className="about-project-introduction">
              {aboutContent.projectIntroduction.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
            </div>
            <a className="about-text-link" href="#projects">View PaperStack architecture <span aria-hidden="true">↓</span></a>
          </div>
          <div className="about-hero-index" aria-hidden="true"><span>01</span><span>Introduction</span></div>
        </section>

        <section className="about-section" id="projects">
          <SectionHeading number="02" title={aboutContent.projectsHeading} description={aboutContent.projectsDescription} />
          <div className="about-project-list">
            {projects.map((project) => (
              <ProjectCard key={project.id} project={project} links={aboutLinks.projects[project.id] ?? { github: "", demo: "" }} />
            ))}
          </div>
        </section>

        <section className="about-section about-me" id="about-me">
          <SectionHeading number="03" title={aboutContent.aboutMeHeading} />
          <div className="about-me-copy">
            <p>{aboutContent.aboutMeIntroduction}</p>
            <p>{aboutContent.backgroundPrompt}</p>
          </div>
        </section>

        <section className="about-contact" id="contact">
          <div className="about-contact-copy">
            <p className="about-kicker">04 · Get in touch</p>
            <h2>{aboutContent.contactHeading}</h2>
            <p>{aboutContent.contactDescription}</p>
          </div>
          <ContactLinks links={aboutLinks.contact} />
        </section>

        <footer className="about-footer">
          <span>{aboutContent.name}</span><span>{aboutContent.footerNote}</span><a href="#top">Back to top ↑</a>
        </footer>
      </div>
    </main>
  );
}
