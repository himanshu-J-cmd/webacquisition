import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as ecrAssets from 'aws-cdk-lib/aws-ecr-assets';
import * as ecs from 'aws-cdk-lib/aws-ecs';

export interface ServiceImageOptions {
  readonly includeShared?: boolean;
}

export function serviceContainerImage(serviceDirectory: string, options: ServiceImageOptions = {}): ecs.ContainerImage {
  const includeShared = options.includeShared ?? true;

  return ecs.ContainerImage.fromAsset(path.resolve('..', serviceDirectory), {
    file: 'Dockerfile',
    platform: ecrAssets.Platform.LINUX_AMD64,
    buildContexts: includeShared ? { shared: path.resolve('..', 'shared') } : undefined,
    ignoreMode: cdk.IgnoreMode.DOCKER,
    exclude: ['.dockerignore', 'tests', 'tests/**', '**/__pycache__', '**/*.pyc', '**/*.pyo'],
  });
}
