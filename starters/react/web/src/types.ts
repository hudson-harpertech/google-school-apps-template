// What the server sends. Keep in step with app/api.py.
export interface Me {
  email: string;
  roles: string[];
  title: string;
  env: "live" | "preview" | "local" | "quality";
  can_post: boolean;
  can_delete: boolean;
}

export interface Announcement {
  id: string;
  text: string;
  author: string;
  created: string; // ISO time
}
