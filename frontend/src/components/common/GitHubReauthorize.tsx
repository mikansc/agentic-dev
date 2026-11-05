import { githubLoginUrl } from '../../services/api';
import { Button, Muted, Row } from '../../styles/ui';

/** Signs in with GitHub again and comes back to the current URL. */
export function GitHubReauthorize({ message }: { message: string }) {
  const here = `${window.location.pathname}${window.location.search}`;
  return (
    <Row>
      <Muted>{message}</Muted>
      <Button as="a" href={githubLoginUrl(here)}>
        Reautorize o GitHub
      </Button>
    </Row>
  );
}
