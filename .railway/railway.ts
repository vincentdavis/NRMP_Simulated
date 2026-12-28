// This app's service on Railway (docs/DEPLOY.md, "Railway configuration"). Railway does not read this file during a
// deploy: `railway config plan` shows what would change, and `railway config apply` changes the service.
import { defineRailway, github, project, service } from "railway/iac";

// The Railway project also holds services of other repositories. With a name of its own, this file can only change or
// delete what is declared here; renaming it would not take the service along (`railway config partials transfer`).
export const partial = "NRMP_Simulated";

export default defineRailway(() => {
  const web = service("NRMP_Simulated", {
    source: github("vincentdavis/NRMP_Simulated", { branch: "production", checkSuites: false }),
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    // Once per deploy, in the new image, before it receives traffic; a failure stops the deploy.
    preDeploy: "python manage.py migrate --noinput",
    healthcheck: "/healthz",
    healthcheckTimeout: 120,
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 5 },
    replicas: { "us-west2": 1 },
    domains: [{ domain: "nrmp-simulated.heteroskedastic.org", port: 8080 }],
    networking: { privateNetworkEndpoint: "nrmpsimulated" },
  });

  return project("Odds and Ends", {
    // Variables (SECRET_KEY, DATABASE_URL ...) are set on Railway only: this file neither reads nor changes them.
    variables: { managed: false },
    resources: [web],
  });
});
