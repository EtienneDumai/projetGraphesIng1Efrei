import { provideHttpClient, withFetch } from '@angular/common/http';
import { Component } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';

import { MetroMap } from './app/components/metro-map/metro-map.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [MetroMap],
  template: '<app-metro-map />',
  host: { class: 'block h-dvh w-full' },
})
class MapPreview {}

bootstrapApplication(MapPreview, { providers: [provideHttpClient(withFetch())] })
  .catch((error) => console.error(error));
