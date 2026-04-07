import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect } from 'vitest';
import { SearchGroup } from '../../components/search/SearchGroup';

describe('SearchGroup', () => {
  it('renders the label and count', () => {
    render(
      <SearchGroup label="Documenti" count={5}>
        <div>Item</div>
      </SearchGroup>,
    );
    expect(screen.getByText('Documenti')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
  });

  it('renders children by default (not collapsed)', () => {
    render(
      <SearchGroup label="Group" count={1}>
        <div>Child content</div>
      </SearchGroup>,
    );
    expect(screen.getByText('Child content')).toBeInTheDocument();
  });

  it('has aria-expanded=true by default', () => {
    render(
      <SearchGroup label="Group" count={1}>
        <div>Content</div>
      </SearchGroup>,
    );
    expect(screen.getByRole('button')).toHaveAttribute('aria-expanded', 'true');
  });

  it('collapses children on click', async () => {
    const user = userEvent.setup();
    render(
      <SearchGroup label="Group" count={1}>
        <div>Content</div>
      </SearchGroup>,
    );
    await user.click(screen.getByRole('button'));
    expect(screen.queryByText('Content')).not.toBeInTheDocument();
    expect(screen.getByRole('button')).toHaveAttribute('aria-expanded', 'false');
  });

  it('expands again on second click', async () => {
    const user = userEvent.setup();
    render(
      <SearchGroup label="Group" count={1}>
        <div>Content</div>
      </SearchGroup>,
    );
    await user.click(screen.getByRole('button'));
    expect(screen.queryByText('Content')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button'));
    expect(screen.getByText('Content')).toBeInTheDocument();
  });
});
