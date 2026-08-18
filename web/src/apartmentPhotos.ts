// Real photos, keyed by apartment code - same pattern as Avatar.tsx's
// avatar images (a static asset swapped in, no upload feature). Chosen
// deliberately over a URL field: Render's ephemeral disk already broke two
// other features this session that tried to persist a file on it
// (gmail_token.json, SQLite), and an upload-through-the-app photo feature
// would hit the exact same wall.
//
// Empty until real photos are provided - every apartment falls back to a
// placeholder (see ApartmentPhoto.tsx) until then. To add one: drop the
// file in src/assets/apartments/, import it below, and add an entry keyed
// by the apartment's code.
export const APARTMENT_PHOTOS: Record<string, string> = {};
