import { About } from "../components/home/About";
import { Hero } from "../components/home/Hero";
import { HowItWorks } from "../components/home/HowItWorks";
import { Scenarios } from "../components/home/Scenarios";
import { Travelers } from "../components/home/Travelers";

export function HomePage() {
  return (
    <main id="main" tabIndex={-1}>
      <Hero />
      <Travelers />
      <Scenarios />
      <HowItWorks />
      <About />
    </main>
  );
}
