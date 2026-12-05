/** An answer that is not one. The status is the web's: 404 not open or not there, 410 closed to save memory. */
export class ApiError extends Error {
  constructor(status, text) { super(text); this.status = status; }
}
