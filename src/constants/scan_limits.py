# Safety stop for the student capture loop: it normally ends when the first
# student is seen again, but an unreadable name/portrait would never repeat and
# tapping Next forever. There are far fewer students than this.
MAX_STUDENT_CAPTURES = 500
